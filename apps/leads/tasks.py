"""Async tasks for the leads app (Django-Q2)."""
from __future__ import annotations

import logging
import time

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

logger = logging.getLogger(__name__)


# Une tâche django-q2 est interrompue après Q_CLUSTER['timeout'] (120 s) : on
# s'arrête bien avant et une nouvelle tâche prend la suite.
BULK_TIME_BUDGET_SECONDS = 60


def send_bulk_emails_task(composition_id: int, html_body: str, delay_seconds: float) -> dict:
    """Envoie un email groupé, un destinataire à la fois, avec un délai entre chaque.

    Peut être rejouée sans risque : seuls les destinataires encore en attente
    sont traités, et chacun est réservé en base avant l'appel à Brevo. En cas
    d'arrêt brutal pendant un appel, ce destinataire reste au statut « interrompu »
    plutôt que de risquer un doublon.
    """
    from core.services.email_backends import brevo_service
    from .email_models import BulkEmailRecipient, EmailComposition

    Status = BulkEmailRecipient.Status
    composition = EmailComposition.objects.filter(pk=composition_id).first()
    if composition is None:
        logger.error("Envoi groupé #%s introuvable", composition_id)
        return {'error': 'Composition not found'}

    recipients = BulkEmailRecipient.objects.filter(composition=composition)
    pending = list(recipients.filter(status=Status.PENDING).values_list('pk', 'email'))
    deadline = time.monotonic() + BULK_TIME_BUDGET_SECONDS

    for i, (pk, email) in enumerate(pending):
        claimed = recipients.filter(pk=pk, status=Status.PENDING).update(
            status=Status.SENDING, updated_at=timezone.now(),
        )
        if not claimed:
            continue  # Déjà pris en charge par une autre exécution

        try:
            result = brevo_service.send_email(
                to_email=email,
                subject=composition.subject,
                html_content=html_body,
                tags=['bulk-email', 'prospection'],
            )
            success, error = bool(result.get('success')), result.get('error')
        except Exception as exc:
            success, error = False, exc
        except SystemExit:
            # Délai de django-q2 dépassé (appel bloqué) : les suivants partiront quand même.
            _continue_bulk_send(composition_id, html_body, delay_seconds)
            raise

        if not success:
            logger.error("Envoi groupé #%s : échec pour %s : %s", composition_id, email, error)
        recipients.filter(pk=pk).update(
            status=Status.SENT if success else Status.FAILED, updated_at=timezone.now(),
        )

        if i == len(pending) - 1:
            break
        if time.monotonic() >= deadline:
            _continue_bulk_send(composition_id, html_body, delay_seconds)
            break
        if delay_seconds > 0:
            time.sleep(delay_seconds)

    counts = {status: recipients.filter(status=status).count() for status in Status}
    if not counts[Status.PENDING] and composition.sent_at is None:
        EmailComposition.objects.filter(pk=composition_id).update(sent_at=timezone.now())

    logger.info(
        "Envoi groupé #%s : %d envoyés, %d échecs, %d en attente",
        composition_id, counts[Status.SENT], counts[Status.FAILED], counts[Status.PENDING],
    )
    return {
        'total': sum(counts.values()),
        'success': counts[Status.SENT],
        'failed': counts[Status.FAILED],
        'pending': counts[Status.PENDING],
    }


def _continue_bulk_send(composition_id: int, html_body: str, delay_seconds: float) -> None:
    from django_q.tasks import async_task

    async_task(
        'apps.leads.tasks.send_bulk_emails_task',
        composition_id=composition_id,
        html_body=html_body,
        delay_seconds=delay_seconds,
        task_name=f'bulk_email_{composition_id}_{timezone.now():%Y%m%d_%H%M%S}',
    )


def send_newsletter_campaign_task(campaign_id: int) -> dict:
    """Envoie une campagne newsletter à tous les abonnés actifs.

    Appelé via django-q2 async_task depuis l'admin.
    Chaque abonné reçoit un email individuel avec lien de désinscription.
    Délai de 1s entre chaque envoi pour respecter les limites Brevo.
    """
    from core.services.email_backends import brevo_service
    from .models import EmailSubscriber, NewsletterCampaign

    try:
        campaign = NewsletterCampaign.objects.get(pk=campaign_id)
    except NewsletterCampaign.DoesNotExist:
        logger.error("Campagne newsletter #%d introuvable", campaign_id)
        return {'error': 'Campaign not found'}

    # Réservation atomique : deux clics simultanés ne lancent qu'un seul envoi.
    claimed = NewsletterCampaign.objects.filter(
        pk=campaign_id, status=NewsletterCampaign.Status.DRAFT,
    ).update(status=NewsletterCampaign.Status.SENDING)
    if not claimed:
        logger.warning("Campagne newsletter #%d déjà envoyée ou en cours", campaign_id)
        return {'error': 'Campagne déjà envoyée ou en cours d\'envoi'}
    campaign.status = NewsletterCampaign.Status.SENDING

    subscribers = EmailSubscriber.objects.filter(is_active=True).values_list('email', flat=True)
    emails = list(subscribers)
    campaign.recipients_count = len(emails)
    campaign.save(update_fields=['recipients_count'])

    if not emails:
        campaign.status = NewsletterCampaign.Status.SENT
        campaign.sent_at = timezone.now()
        campaign.save(update_fields=['status', 'sent_at'])
        return {'total': 0, 'success': 0, 'failed': []}

    # Build HTML with premium template + unsubscribe link
    branding = getattr(settings, 'INVOICE_BRANDING', {})
    site_url = str(getattr(settings, 'SITE_URL', 'https://traitdunion.studio')).rstrip('/')
    if 'localhost' in site_url or '127.0.0.1' in site_url:
        site_url = 'https://traitdunion.studio'

    success_count = 0
    failed_emails = []

    for i, email in enumerate(emails):
        # Personalized unsubscribe link per recipient (HMAC-signed)
        from .models import make_unsubscribe_url
        unsub_url = make_unsubscribe_url(email)

        html_body = render_to_string('emails/newsletter_campaign.html', {
            'subject': campaign.subject,
            'body_content': campaign.body_html,
            'branding': branding,
            'site_url': site_url,
            'unsubscribe_url': unsub_url,
            'email': email,
        })

        try:
            result = brevo_service.send_email(
                to_email=email,
                subject=campaign.subject,
                html_content=html_body,
                tags=['newsletter', f'campaign-{campaign.pk}'],
            )
            if result.get('success'):
                success_count += 1
            else:
                failed_emails.append(email)
                logger.error("Newsletter #%d: échec envoi à %s: %s", campaign.pk, email, result.get('error'))
        except Exception as e:
            failed_emails.append(email)
            logger.error("Newsletter #%d: erreur envoi à %s: %s", campaign.pk, email, e)

        # Throttle
        if i < len(emails) - 1:
            time.sleep(0.2)

    # Update campaign
    campaign.sent_count = success_count
    campaign.failed_count = len(failed_emails)
    campaign.status = NewsletterCampaign.Status.SENT if not failed_emails else NewsletterCampaign.Status.SENT
    campaign.sent_at = timezone.now()
    campaign.save(update_fields=['sent_count', 'failed_count', 'status', 'sent_at'])

    logger.info(
        "Newsletter #%d envoyée: %d/%d OK, %d échecs",
        campaign.pk, success_count, len(emails), len(failed_emails),
    )

    return {
        'total': len(emails),
        'success': success_count,
        'failed': failed_emails,
    }


def send_article_as_newsletter_task(article_id: int) -> dict:
    """Envoie un article des Chroniques TUS comme newsletter à tous les abonnés actifs.

    Crée automatiquement une NewsletterCampaign pour le suivi.
    Chaque abonné reçoit un email individuel avec lien de désinscription signé.
    """
    from core.services.email_backends import brevo_service
    from apps.chroniques.models import Article
    from .models import EmailSubscriber, NewsletterCampaign, make_unsubscribe_url

    try:
        article = Article.objects.get(pk=article_id)
    except Article.DoesNotExist:
        logger.error("Article #%d introuvable pour newsletter", article_id)
        return {'error': 'Article not found'}

    # Create campaign for tracking
    campaign = NewsletterCampaign.objects.create(
        subject=f"📰 {article.title}",
        body_html=article.excerpt or article.title,
        status=NewsletterCampaign.Status.SENDING,
    )

    subscribers = list(EmailSubscriber.objects.filter(is_active=True).values_list('email', flat=True))
    campaign.recipients_count = len(subscribers)
    campaign.save(update_fields=['recipients_count'])

    if not subscribers:
        campaign.status = NewsletterCampaign.Status.SENT
        campaign.sent_at = timezone.now()
        campaign.save(update_fields=['status', 'sent_at'])
        return {'total': 0, 'success': 0, 'failed': []}

    site_url = str(getattr(settings, 'SITE_URL', 'https://traitdunion.studio')).rstrip('/')
    if 'localhost' in site_url or '127.0.0.1' in site_url:
        site_url = 'https://traitdunion.studio'

    article_url = f"{site_url}{article.get_absolute_url()}"

    # Cover image URL
    cover_image_url = ''
    if article.cover_image:
        cover_url = article.cover_image.url
        if cover_url.startswith('http'):
            cover_image_url = cover_url
        else:
            cover_image_url = f"{site_url}{cover_url}"

    success_count = 0
    failed_emails = []

    for i, email in enumerate(subscribers):
        unsub_url = make_unsubscribe_url(email)

        html_body = render_to_string('emails/newsletter_article.html', {
            'title': article.title,
            'subtitle': article.subtitle or '',
            'category': article.category.name if article.category else '',
            'excerpt': article.excerpt or article.meta_description or article.title,
            'cover_image_url': cover_image_url,
            'article_url': article_url,
            'unsubscribe_url': unsub_url,
            'site_url': site_url,
        })

        try:
            result = brevo_service.send_email(
                to_email=email,
                subject=f"📰 {article.title}",
                html_content=html_body,
                tags=['newsletter', 'article', f'article-{article.slug}'],
            )
            if result.get('success'):
                success_count += 1
            else:
                failed_emails.append(email)
        except Exception as e:
            failed_emails.append(email)
            logger.error("Newsletter article: erreur envoi à %s: %s", email, e)

        if i < len(subscribers) - 1:
            time.sleep(0.2)

    campaign.sent_count = success_count
    campaign.failed_count = len(failed_emails)
    campaign.status = NewsletterCampaign.Status.SENT
    campaign.sent_at = timezone.now()
    campaign.save(update_fields=['sent_count', 'failed_count', 'status', 'sent_at'])

    logger.info(
        "Newsletter article '%s': %d/%d OK, %d échecs",
        article.title, success_count, len(subscribers), len(failed_emails),
    )

    return {
        'total': len(subscribers),
        'success': success_count,
        'failed': failed_emails,
        'campaign_id': campaign.pk,
    }
