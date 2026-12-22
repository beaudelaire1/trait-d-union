"""Scénarios d'envoi de tous les emails du site, avec des données factices.

Chaque scénario passe par le vrai code d'envoi, jamais par un rendu direct du
template : on vérifie ainsi que les variables fournies par l'expéditeur sont
bien celles que le template affiche. Utilisé par ``test_email_rendering.py``.

Aucun email réel ne part : ``capture`` lit la boîte locmem de Django et
remplace le client de l'API Brevo.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import Client

FAKE_PDF = b'%PDF-1.4 factice'
BREVO_CLASS = 'core.services.email_backends.BrevoEmailService'


@dataclass
class Captured:
    """Un email capturé, quel que soit le canal d'envoi."""

    subject: str
    to: list[str]
    html: str
    text: str
    attachments: list[str] = field(default_factory=list)


def _from_django(message) -> Captured:
    html, text = '', message.body
    if message.content_subtype == 'html':
        html, text = message.body, ''
    for content, mimetype in getattr(message, 'alternatives', []):
        if mimetype == 'text/html':
            html = content
    return Captured(
        subject=message.subject,
        to=list(message.to),
        html=html,
        text=text,
        attachments=[a[0] for a in message.attachments],
    )


def _from_brevo(payload) -> Captured:
    return Captured(
        subject=payload.subject,
        to=[recipient.email for recipient in payload.to],
        html=payload.html_content,
        text=payload.text_content or '',
        attachments=[attachment.name for attachment in payload.attachment or []],
    )


def capture(scenario, *, brevo: bool = False) -> list[Captured]:
    """Joue un scénario et renvoie les emails produits.

    ``brevo=True`` simule la production, où la clé Brevo est renseignée : on lit
    alors le contenu exact qui partirait vers l'API. Sinon, les emails passent
    par le backend locmem de Django.
    """
    captured: list[Captured] = []

    def fake_send(payload):
        captured.append(_from_brevo(payload))
        return SimpleNamespace(message_id='factice')

    mail.outbox = []
    with (
        patch(f'{BREVO_CLASS}.is_configured', return_value=brevo),
        patch(f'{BREVO_CLASS}.api_instance', SimpleNamespace(send_transac_email=fake_send)),
        patch('apps.devis.models.Quote.generate_pdf', return_value=FAKE_PDF),
        patch('apps.factures.models.Invoice.generate_pdf', return_value=FAKE_PDF),
        patch('core.tasks._is_qcluster_running', return_value=False),
    ):
        scenario()
    captured.extend(_from_django(message) for message in mail.outbox)
    mail.outbox = []
    return captured


# ── Données factices ─────────────────────────────────────────────────────────

def make_user(**kwargs) -> User:
    data = {
        'username': 'marie.exemple', 'email': 'marie@exemple.test',
        'password': 'Fact1ce!Pass', 'first_name': 'Marie', 'last_name': 'Exemple',
    }
    data.update(kwargs)
    return User.objects.create_user(**data)


def make_profile():
    from apps.clients.models import ClientProfile

    user = make_user()
    profile, _ = ClientProfile.objects.get_or_create(user=user)
    profile.full_name = 'Marie Exemple'
    profile.email = user.email
    profile.company_name = 'Atelier Exemple'
    profile.save()
    return profile


def make_project():
    from apps.clients.models import Project

    return Project.objects.create(
        client=make_profile(), name='Site vitrine Atelier Exemple', status='development',
    )


def make_quote(profile=None):
    from apps.devis.models import Quote, QuoteItem

    quote = Quote.objects.create(client=profile or make_profile())
    QuoteItem.objects.create(
        quote=quote, description='Conception et développement du site vitrine',
        quantity=Decimal('1'), unit_price=Decimal('2400.00'), tax_rate=Decimal('8.50'),
    )
    QuoteItem.objects.create(
        quote=quote, description='Formation à la prise en main (demi-journée)',
        quantity=Decimal('2'), unit_price=Decimal('180.00'), tax_rate=Decimal('8.50'),
    )
    quote.compute_totals()
    return quote


def make_invoice(tax_rate='0.00', amount_paid='0.00'):
    from apps.factures.models import Invoice, InvoiceItem

    invoice = Invoice.objects.create(quote=make_quote())
    InvoiceItem.objects.create(
        invoice=invoice, description='Conception et développement du site vitrine',
        quantity=Decimal('1'), unit_price=Decimal('2400.00'), tax_rate=Decimal(tax_rate),
    )
    InvoiceItem.objects.create(
        invoice=invoice, description='Formation à la prise en main (demi-journée)',
        quantity=Decimal('2'), unit_price=Decimal('180.00'), tax_rate=Decimal(tax_rate),
    )
    invoice.compute_totals()
    invoice.amount_paid = Decimal(amount_paid)
    invoice.save()
    return invoice


def make_lead():
    from apps.leads.models import BudgetRange, Lead, ProjectTypeChoice

    return Lead.objects.create(
        name='Marie Exemple', email='marie@exemple.test',
        project_type=ProjectTypeChoice.SITE, budget=BudgetRange.MEDIUM,
        message=(
            "Bonjour,\nNous ouvrons un second atelier à Rémire-Montjoly et notre "
            "site actuel ne permet pas de prendre rendez-vous."
        ),
        existing_url='https://atelier.exemple.test', ip_address='192.0.2.10',
    )


def make_composition(body_html=None):
    from apps.leads.email_models import EmailComposition

    return EmailComposition.objects.create(
        to_emails='marie@exemple.test', subject='Votre projet de site vitrine',
        body_html=body_html or RICH_BODY, created_by=make_user(username='equipe', is_staff=True),
    )


# Reprend les styles « thème sombre » que contiennent les modèles enregistrés.
RICH_BODY = (
    '<p>Bonjour,</p>'
    '<p>Suite à nos échanges, voici notre <strong>proposition</strong> :</p>'
    '<ul><li>Maquette du site</li><li>Mise en ligne</li></ul>'
    '<div style="background-color: rgba(34, 197, 94, 0.1); border: 1px solid '
    'rgba(34, 197, 94, 0.3); border-radius: 12px; padding: 18px;">'
    '<p style="color: #4ADE80; margin: 0;">Moins d\'erreurs, moins de temps perdu.</p></div>'
    '<p><a href="/services/">Voir nos services</a></p>'
    '<p style="color: rgba(246, 247, 251, 0.6);">Bien à vous,</p>'
    '<p style="margin: 5px 0; font-weight: 600;">L\'équipe Trait d\'Union Studio</p>'
)


# ── Espace client ────────────────────────────────────────────────────────────

def welcome():
    from apps.clients.services import send_welcome_email
    send_welcome_email(make_user(), 'mdp-temporaire-factice', context_label='Devis DEV-2026-042')


def password_reset_by_admin():
    from apps.clients.services import reset_password_and_notify
    reset_password_and_notify(make_profile().user)


def password_changed():
    from apps.clients.services import send_password_changed_email
    send_password_changed_email(make_user())


def milestone_completed():
    from apps.clients.models import ProjectMilestone

    project = make_project()
    ProjectMilestone.objects.create(project=project, title='Mise en ligne', status='pending', order=2)
    milestone = ProjectMilestone.objects.create(
        project=project, title='Maquettes validées', status='pending', order=1,
    )
    milestone.status = 'completed'
    milestone.save()


def comment_admin():
    from apps.clients.models import ProjectComment
    from apps.clients.services import send_new_comment_notification_to_admin

    project = make_project()
    send_new_comment_notification_to_admin(ProjectComment.objects.create(
        project=project, author=project.client.user,
        message='Bonjour,\nPeut-on remplacer la photo de la page d\'accueil ?',
    ))


# ── Devis, factures, paiements ───────────────────────────────────────────────

def quote_sent():
    from apps.devis.email_service import send_quote_email
    send_quote_email(make_quote())


def quote_code():
    from apps.devis.email_service import send_quote_validation_code
    send_quote_validation_code(
        make_quote(), SimpleNamespace(token='jeton-factice', code='482913'),
    )


def quote_accepted_admin():
    from apps.devis.application.quote_validation import _notify_admin_quote_accepted
    _notify_admin_quote_accepted(
        make_quote(), {'timestamp': '2026-12-22T10:30:00-03:00', 'ip': '192.0.2.10'},
    )


def quote_request():
    """Deux emails : accusé de réception au client, puis alerte interne."""
    from apps.devis.models import QuoteRequest
    from core.tasks import _task_notify_quote_request

    request = QuoteRequest.objects.create(
        client_name='Marie Exemple', email='marie@exemple.test', phone='+594 694 00 00 00',
        address='1 rue de l\'Exemple, 97300 Cayenne',
        message='Création d\'un site vitrine avec prise de rendez-vous.',
    )
    _task_notify_quote_request(request.pk)


def quote_deposit():
    from core.services.payment_email_service import send_quote_deposit_confirmation_email
    assert send_quote_deposit_confirmation_email(make_quote())


def invoice_sent():
    from apps.factures.services import PremiumEmailService
    assert PremiumEmailService().send_invoice_notification(make_invoice())


def invoice_sent_with_payment():
    from apps.factures.services import PremiumEmailService
    assert PremiumEmailService().send_invoice_notification(
        make_invoice(tax_rate='8.50'),
        payment_url='https://traitdunion.studio/factures/payer/jeton-factice/',
    )


def invoice_created_admin():
    from core.tasks import _task_notify_invoice_created
    _task_notify_invoice_created(make_invoice().pk)


def invoice_paid():
    from core.services.payment_email_service import send_invoice_payment_confirmation_email
    assert send_invoice_payment_confirmation_email(make_invoice(amount_paid='2760.00'))


def invoice_partially_paid():
    from core.services.payment_email_service import send_invoice_payment_confirmation_email
    assert send_invoice_payment_confirmation_email(
        make_invoice(amount_paid='1000.00'), is_partial=True,
    )


# ── Contact, relances, rapports ──────────────────────────────────────────────

def lead_confirmation():
    from apps.leads.services import EmailService
    assert EmailService.send_confirmation_email(make_lead())


def lead_admin():
    from apps.leads.services import EmailService
    assert EmailService.send_admin_notification(make_lead())


def lead_followup_j2():
    from apps.leads.management.commands.followup_leads import Command
    Command()._send_followup_j2(make_lead())


def lead_followup_j7():
    from apps.leads.management.commands.followup_leads import Command
    Command()._send_followup_j7(make_lead())


def simulator_report():
    """Deux emails : rapport au demandeur, puis alerte interne."""
    from apps.simulateur.models import SimulatorReport
    from apps.simulateur.services import SimulatorReportService

    SimulatorReportService.send(
        SimulatorReport.objects.create(
            email='marie@exemple.test', name='Marie Exemple', company='Atelier Exemple',
            tool_slug='tresorerie', tool_name='Trésorerie & point mort',
        ),
        pdf_bytes=FAKE_PDF,
    )


def field_diagnostic_report():
    from apps.diagnostic.models import FieldDiagnostic
    from apps.diagnostic.views import send_field_report

    diag = FieldDiagnostic.objects.create(
        company_name='Atelier Exemple', contact_name='Marie Exemple',
        contact_email='marie@exemple.test', results={'factice': True},
    )
    with patch('apps.diagnostic.views._render_field_pdf', return_value=('diagnostic.pdf', FAKE_PDF)):
        ok, detail = send_field_report(diag)
    assert ok, detail


# ── Messages composés par l'équipe et newsletters ────────────────────────────

def composed_email():
    from apps.leads.email_views import EmailComposeView
    assert EmailComposeView()._send_email(make_composition())


def prospecting_api():
    from apps.messaging import views

    request = SimpleNamespace(
        method='POST', user=SimpleNamespace(is_staff=True),
        body=json.dumps({
            'recipients': ['marie@exemple.test'], 'subject': 'Simplifiez votre gestion',
            'content': RICH_BODY,
        }).encode(),
    )
    response = views.send_email_api(request)
    assert response.status_code == 200, response.content


def newsletter_campaign():
    from apps.leads.models import EmailSubscriber, NewsletterCampaign
    from apps.leads.tasks import send_newsletter_campaign_task

    EmailSubscriber.objects.create(email='marie@exemple.test')
    campaign = NewsletterCampaign.objects.create(
        subject='Trois repères pour bien choisir son site', body_html=RICH_BODY,
    )
    assert send_newsletter_campaign_task(campaign.pk)['success'] == 1


def newsletter_article():
    from apps.chroniques.models import Article, Category
    from apps.leads.models import EmailSubscriber
    from apps.leads.tasks import send_article_as_newsletter_task

    EmailSubscriber.objects.create(email='marie@exemple.test')
    article = Article.objects.create(
        title='Pourquoi votre site doit rester simple',
        subtitle='Moins de pages, plus de clarté', slug='site-simple',
        category=Category.objects.create(name='Méthode', slug='methode'),
        excerpt='Un site clair aide vos clients à trouver l\'essentiel en quelques secondes.',
        body='<p>Texte factice.</p>', cover_image='chroniques/covers/factice.jpg',
    )
    assert send_article_as_newsletter_task(article.pk)['success'] == 1


# ── Comptes (django-allauth), via les vraies vues ────────────────────────────

def _post_signup(email):
    """L'inscription publique est fermée : on l'ouvre pour contrôler ces emails."""
    with patch('core.adapters.InvitationOnlyAccountAdapter.is_open_for_signup', return_value=True):
        Client().post('/accounts/signup/', {
            'email': email, 'password1': 'Fact1ce!Pass-2026', 'password2': 'Fact1ce!Pass-2026',
        })


def account_signup():
    _post_signup('nouveau@exemple.test')


def account_confirm_email():
    from allauth.account.models import EmailAddress

    user = make_user()
    EmailAddress.objects.create(user=user, email=user.email, verified=False, primary=True)
    Client().post('/accounts/login/', {'login': user.email, 'password': 'Fact1ce!Pass'})


def account_password_reset():
    make_user()
    Client().post('/accounts/password/reset/', {'email': 'marie@exemple.test'})


def account_unknown():
    Client().post('/accounts/password/reset/', {'email': 'inconnu@exemple.test'})


def account_already_exists():
    from allauth.account.models import EmailAddress

    user = make_user()
    EmailAddress.objects.create(user=user, email=user.email, verified=True, primary=True)
    _post_signup(user.email)


SCENARIOS = {
    function.__name__: function for function in (
        welcome, password_reset_by_admin, password_changed, milestone_completed, comment_admin,
        quote_sent, quote_code, quote_accepted_admin, quote_request, quote_deposit,
        invoice_sent, invoice_sent_with_payment, invoice_created_admin, invoice_paid,
        invoice_partially_paid, lead_confirmation, lead_admin, lead_followup_j2,
        lead_followup_j7, simulator_report, field_diagnostic_report, composed_email,
        prospecting_api, newsletter_campaign, newsletter_article, account_signup,
        account_confirm_email, account_password_reset, account_unknown, account_already_exists,
    )
}

# Les newsletters partent uniquement par Brevo, sans repli sur Django.
BREVO_ONLY = {'newsletter_campaign', 'newsletter_article'}
