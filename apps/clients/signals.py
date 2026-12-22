"""Signal handlers for automatic client notifications."""
import logging

from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.devis.models import Quote
from apps.factures.models import Invoice
from apps.clients.models import ClientNotification, ProjectMilestone

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Quote)
def notify_quote_created(sender, instance, created, **kwargs):
    """Send notification when a new quote is created."""
    if not (created and instance.status == 'sent'):
        return
    try:
        profile = instance.client  # Quote.client IS a ClientProfile now
        if profile and profile.has_portal_access:
            ClientNotification.objects.create(
                client=profile,
                notification_type='quote',
                title='Nouveau devis disponible',
                message=f'Un nouveau devis #{instance.number} a été créé pour vous.',
                related_url=f'/ecosysteme-tus/devis/{instance.pk}/'
            )
    except Exception:
        logger.exception("Erreur notification création devis %s", instance.pk)


@receiver(post_save, sender=Quote)
def notify_quote_accepted(sender, instance, created, **kwargs):
    """Send notification when a quote is accepted (only once)."""
    if created:
        return
    if not (instance.status == 'accepted' and instance.signed_at):
        return
    try:
        profile = instance.client
        if profile and profile.has_portal_access and not ClientNotification.objects.filter(
            client=profile, notification_type='quote',
            title='Devis accepté', related_url=f'/ecosysteme-tus/devis/{instance.pk}/'
        ).exists():
            ClientNotification.objects.create(
                client=profile,
                notification_type='quote',
                title='Devis accepté',
                message=f'Votre devis #{instance.number} a été accepté. Nous commençons votre projet !',
                related_url=f'/ecosysteme-tus/devis/{instance.pk}/'
            )
    except Exception:
        logger.exception("Erreur notification acceptation devis %s", instance.pk)


def _resolve_invoice_profile(invoice):
    """Retourne le ClientProfile de la facture (direct ou via devis)."""
    return invoice.client or (invoice.quote.client if invoice.quote else None)


@receiver(post_save, sender=Invoice)
def notify_invoice_created(sender, instance, created, **kwargs):
    """Send notification when a new invoice is created."""
    if not (created and instance.status == 'sent'):
        return
    try:
        profile = _resolve_invoice_profile(instance)
        if profile and profile.has_portal_access:
            ClientNotification.objects.create(
                client=profile,
                notification_type='invoice',
                title='Nouvelle facture disponible',
                message=f'La facture #{instance.number} est disponible pour un montant de {instance.total_ttc}€.',
                related_url=f'/ecosysteme-tus/factures/{instance.pk}/'
            )
    except Exception:
        logger.exception("Erreur notification création facture %s", instance.pk)


@receiver(post_save, sender=Invoice)
def notify_invoice_paid(sender, instance, created, **kwargs):
    """Send notification when an invoice is paid (only once)."""
    if created:
        return
    if not (instance.status == 'paid' and instance.paid_at):
        return
    try:
        profile = _resolve_invoice_profile(instance)
        if profile and profile.has_portal_access and not ClientNotification.objects.filter(
            client=profile, notification_type='invoice',
            title='Paiement reçu', related_url=f'/ecosysteme-tus/factures/{instance.pk}/'
        ).exists():
            ClientNotification.objects.create(
                client=profile,
                notification_type='invoice',
                title='Paiement reçu',
                message=f'Votre paiement pour la facture #{instance.number} a été reçu. Merci !',
                related_url=f'/ecosysteme-tus/factures/{instance.pk}/'
            )
    except Exception:
        logger.exception("Erreur notification paiement facture %s", instance.pk)


# ==============================================================================
# MILESTONE NOTIFICATIONS (in-app + email)
# ==============================================================================

@receiver(post_save, sender=ProjectMilestone)
def notify_milestone_completed(sender, instance, created, **kwargs):
    """Notify client when a milestone is completed (in-app + email)."""
    if created:
        return
    if instance.status != 'completed':
        return

    project = instance.project
    profile = project.client
    if not profile or not profile.has_portal_access:
        return

    # Avoid duplicate notifications
    notif_url = f'/ecosysteme-tus/projets/{project.pk}/'
    notif_title = f'Jalon terminé : {instance.title}'
    if ClientNotification.objects.filter(
        client=profile, title=notif_title, related_url=notif_url,
    ).exists():
        return

    try:
        # In-app notification
        ClientNotification.objects.create(
            client=profile,
            notification_type='project',
            title=notif_title,
            message=f'Le jalon « {instance.title} » de votre projet {project.name} est terminé.',
            related_url=notif_url,
        )

        # Email notification (async, best-effort)
        if profile.email_notifications and profile.user:
            _send_milestone_email(profile, project, instance)

    except Exception:
        logger.exception("Erreur notification jalon %s", instance.pk)


def _send_milestone_email(profile, project, milestone):
    """Send milestone completion email to client (best-effort)."""
    from django.conf import settings
    from django.template.loader import render_to_string

    from core.services.email_rendering import html_to_text, site_base_url

    user = profile.user
    first_name = user.first_name or (profile.full_name or '').partition(' ')[0]
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'contact@traitdunion.studio')

    # Count progress
    total = project.milestones.count()
    done = project.milestones.filter(status='completed').count()
    pct = int((done / total) * 100) if total > 0 else 0

    subject = f"Jalon terminé — {project.name}"

    html = render_to_string('emails/milestone_completed.html', {
        'first_name': first_name,
        'project_name': project.name,
        'milestone_title': milestone.title,
        'done': done,
        'total': total,
        'pct': pct,
        'project_url': f"{site_base_url()}/ecosysteme-tus/projets/{project.pk}/",
    })

    try:
        from core.services.email_backends import brevo_service
        if brevo_service.is_configured():
            brevo_service.send_email(
                to_email=user.email,
                to_name=first_name or None,
                subject=subject,
                html_content=html,
                from_email=from_email,
                from_name=getattr(settings, 'DEFAULT_FROM_NAME', "Trait d'Union Studio"),
                tags=['milestone', 'project', 'notification'],
            )
            logger.info("Email jalon envoyé à %s pour projet %s", user.email, project.name)
            return
    except Exception as exc:
        logger.warning("Brevo indisponible pour notif jalon: %s", exc)

    from django.core.mail import EmailMultiAlternatives
    msg = EmailMultiAlternatives(subject, html_to_text(html), from_email, [user.email])
    msg.attach_alternative(html, "text/html")
    msg.send(fail_silently=True)
