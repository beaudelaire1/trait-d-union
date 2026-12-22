"""Rendu de tous les emails du site, par le vrai code d'envoi."""
from __future__ import annotations

import re
from decimal import Decimal
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.mail import EmailMessage

from core.services.email_rendering import (
    build_html_message,
    html_to_text,
    prepare_rich_html,
    render_composed_email,
    site_base_url,
)
from core.templatetags.email_ui import email_money
from tests import email_scenarios as scenarios
from tests.email_scenarios import BREVO_ONLY, SCENARIOS, capture

pytestmark = pytest.mark.django_db

INJECTION = '<img src=x onerror=alert(1)>'
CASES = [
    pytest.param(name, brevo, id=f"{name}-{'brevo' if brevo else 'django'}")
    for name in SCENARIOS for brevo in (True, False)
    if brevo or name not in BREVO_ONLY
]


@pytest.fixture(autouse=True)
def _fresh_cache():
    """Les limites de fréquence d'allauth sont gardées en cache."""
    cache.clear()
    yield
    cache.clear()


# ── Règles communes à tous les emails ────────────────────────────────────────

@pytest.mark.parametrize('name, brevo', CASES)
def test_email_follows_shared_rules(name, brevo):
    messages = capture(SCENARIOS[name], brevo=brevo)
    assert messages, 'aucun email envoyé'

    for message in messages:
        soup = BeautifulSoup(message.html, 'html.parser')

        # Base commune
        assert soup.find('table', class_='em-card') is not None
        assert "TRAIT D'UNION" in soup.get_text()
        assert soup.html['lang'] == 'fr'
        assert 'max-width:600px' in message.html

        # Du contenu, et un aperçu pour la boîte de réception
        content = soup.find('td', class_='em-content').get_text(' ', strip=True)
        assert len(content) > 40
        preheader = soup.body.find('div').get_text().replace('\u200c', '').strip()
        assert preheader

        # Version texte
        assert len(message.text) > 80
        assert not re.search(r'</?(p|div|table|a|br|strong)\b', message.text)

        # Aucune variable non résolue ni valeur technique
        for rendered in (message.subject, message.text, soup.get_text()):
            assert '{{' not in rendered and '{%' not in rendered
            assert not re.search(r'\bNone\b|example\.com', rendered)
        assert '\n' not in message.subject

        # Liens et images absolus, images décrites
        for link in soup.find_all('a'):
            assert re.match(r'(https?://|mailto:|tel:)', link['href']), link
        for image in soup.find_all('img'):
            assert re.match(r'https?://', image['src']), image
            assert image.has_attr('alt'), image

        # Une seule action principale
        assert len(soup.find_all('table', class_='em-button')) <= 1

        # Les styles essentiels sont en ligne
        for tag in soup.find('td', class_='em-content').find_all(['h1', 'p', 'a']):
            assert tag.get('style'), tag


# ── Contenu attendu ──────────────────────────────────────────────────────────

@pytest.mark.parametrize('name, expected', [
    ('welcome', ['marie@exemple.test', 'mdp-temporaire-factice', '/accounts/login/']),
    ('password_reset_by_admin', ['a été réinitialisé', '/accounts/login/']),
    ('milestone_completed', ['Bonjour Marie,', 'Maquettes validées', '1 jalon sur 2']),
    ('comment_admin', ['Marie Exemple', 'remplacer la photo', '/tus-gestion-secure/clients/project/']),
    ('quote_sent', ['2 760,00 €', '234,60 €', '2 994,60 €', 'Accepter et signer']),
    ('quote_code', ['482913', '30 minutes', '/jeton-factice/']),
    ('quote_accepted_admin', ['2 994,60 €', '22/12/2026 à 14:30 (CET)', '192.0.2.10']),
    ('invoice_sent', ['2 760,00 €', 'article 293 B du CGI', 'Voir la facture en ligne']),
    ('invoice_sent_with_payment', ['2 994,60 €', 'https://traitdunion.studio/factures/payer/jeton-factice/']),
    ('invoice_created_admin', ['Numéro', '2 760,00 €']),
    ('invoice_partially_paid', ['1 000,00 €', '1 760,00 €', 'Solde restant']),
    ('lead_confirmation', ['Bonjour Marie Exemple,', 'Rémire-Montjoly']),
    ('lead_admin', ['marie@exemple.test', 'Rémire-Montjoly', '/tus-gestion-secure/leads/lead/']),
    ('newsletter_campaign', ['Se désinscrire', '/contact/newsletter/unsubscribe/']),
    ('newsletter_article', ['Lire l\'article', 'Se désinscrire']),
])
def test_email_shows_the_data_it_is_given(name, expected):
    message = capture(SCENARIOS[name], brevo=True)[0]
    text = re.sub(r'[\u00a0\u202f]', ' ', message.text)
    for fragment in expected:
        assert fragment in text


def test_quote_request_alert_shows_the_request():
    client, admin = capture(scenarios.quote_request)
    assert client.to == ['marie@exemple.test']
    for fragment in ('Marie Exemple', '+594 694 00 00 00', '97300 Cayenne', 'rendez-vous'):
        assert fragment in admin.text


@pytest.mark.parametrize('name, filename', [
    ('quote_sent', 'dev-'), ('invoice_sent', 'fac'),
    ('simulator_report', 'rapport'), ('field_diagnostic_report', 'diagnostic'),
])
@pytest.mark.parametrize('brevo', [True, False])
def test_pdf_stays_attached(name, filename, brevo):
    attachments = capture(SCENARIOS[name], brevo=brevo)[0].attachments
    assert len(attachments) == 1
    assert filename in attachments[0].lower() and attachments[0].endswith('.pdf')


def test_reset_is_not_announced_as_a_welcome():
    message = capture(scenarios.password_reset_by_admin)[0]
    assert 'Bienvenue' not in message.subject + message.text


def test_missing_client_name_gives_a_plain_greeting():
    def scenario():
        from apps.clients.services import send_password_changed_email
        send_password_changed_email(scenarios.make_user(first_name='', last_name=''))

        from apps.leads.management.commands.followup_leads import Command
        lead = scenarios.make_lead()
        lead.name = ' '
        Command()._send_followup_j2(lead)
        Command()._send_followup_j7(lead)

    messages = capture(scenario)
    assert len(messages) == 3
    for message in messages:
        assert 'Bonjour,' in message.text
        assert not message.subject.startswith((',', ' '))


# ── Données saisies par des tiers ────────────────────────────────────────────

def _comment_with_html():
    from apps.clients.models import ProjectComment
    from apps.clients.services import send_new_comment_notification_to_admin

    project = scenarios.make_project()
    User.objects.filter(pk=project.client.user_id).update(first_name=INJECTION)
    project.client.user.refresh_from_db()
    send_new_comment_notification_to_admin(ProjectComment.objects.create(
        project=project, author=project.client.user, message=INJECTION,
    ))


def _lead_with_html():
    from apps.leads.services import EmailService

    lead = scenarios.make_lead()
    lead.name = lead.message = INJECTION
    EmailService.send_confirmation_email(lead)
    EmailService.send_admin_notification(lead)


def _quote_request_with_html():
    from apps.devis.models import QuoteRequest
    from core.tasks import _task_notify_quote_request

    request = QuoteRequest.objects.create(
        client_name=INJECTION, email='marie@exemple.test', phone='0', address=INJECTION,
        message=INJECTION,
    )
    _task_notify_quote_request(request.pk)


@pytest.mark.parametrize('scenario', [_comment_with_html, _lead_with_html, _quote_request_with_html])
def test_visitor_input_is_escaped(scenario):
    messages = capture(scenario)
    assert messages
    for message in messages:
        assert INJECTION not in message.html
        assert '&lt;img' in message.html


def test_prospecting_template_is_sent_and_personalised_safely():
    from apps.messaging.models import EmailTemplate
    from apps.messaging.services import send_prospection_template

    EmailTemplate.objects.create(
        name='Prospection', slug='prospection-standard', subject='Pour {{ company }}',
        html_template='<p>Bonjour {{ name }}, voici une idée pour {{ company }}.</p>',
    )
    prospect = SimpleNamespace(
        email='marie@exemple.test', contact_name='Marie', company_name='Bois & <b>Fils</b>',
    )
    [message] = capture(lambda: send_prospection_template(prospect))
    assert message.subject == 'Pour Bois & <b>Fils</b>'
    assert 'Bois &amp; &lt;b&gt;Fils' in message.html
    assert 'Bonjour Marie' in message.text


# ── Contenu rédigé dans l'éditeur ────────────────────────────────────────────

def test_dark_theme_colours_become_readable():
    html = prepare_rich_html(
        '<p style="color: #F6F7FB;">Blanc</p><p style="color:#4ADE80">Vert</p>'
        '<a style="background:#0B2DFF;color:#fff" href="/contact/">Bouton</a>'
    )
    light, green, button = BeautifulSoup(html, 'html.parser').find_all(['p', 'a'])
    assert '#5B6275' in light['style']
    assert '#15803D' in green['style']
    assert 'color:#fff' in button['style'], 'le texte d\'un bouton foncé reste blanc'
    assert button['href'] == f'{site_base_url()}/contact/'


def test_full_html_document_is_left_untouched():
    document = '<!DOCTYPE html><html><body><p>Modèle complet</p></body></html>'
    assert render_composed_email('Objet', document) == document


def test_unsubscribe_link_supports_plus_addresses():
    from urllib.parse import parse_qs, urlsplit

    from apps.leads.models import make_unsubscribe_url

    query = parse_qs(urlsplit(make_unsubscribe_url('marie+news@exemple.test')).query)
    assert query['email'] == ['marie+news@exemple.test']


# ── Briques communes ─────────────────────────────────────────────────────────

def test_html_to_text_keeps_links_lists_and_rows():
    text = html_to_text(
        '<h1>Titre</h1><p>Un<br>deux <a href="https://exemple.test/a">ici</a></p>'
        '<ol><li>A</li><li>B</li></ol>'
        '<table class="em-rows"><tr><td>Total</td><td>12 €</td></tr>'
        '<tr><td>Solde</td><td>0 €</td></tr></table>'
        '<p data-text-skip>masqué</p><style>p{}</style>'
    )
    assert text == (
        'Titre\n\nUn\ndeux ici : https://exemple.test/a\n\n1. A\n2. B\n\n'
        'Total : 12 €\nSolde : 0 €\n'
    )


@pytest.mark.parametrize('value, expected', [
    (Decimal('2994.6000'), '2 994,60 €'), (0, '0,00 €'), (Decimal('1234567.891'), '1 234 567,89 €'),
])
def test_email_money(value, expected):
    assert re.sub(r'[\u00a0\u202f]', ' ', email_money(value)) == expected


@pytest.mark.parametrize('url', ['http://localhost:8000', 'http://127.0.0.1:8000/', ''])
def test_local_site_url_never_reaches_an_email(settings, url):
    settings.SITE_URL = url
    assert site_base_url() == 'https://traitdunion.studio'


def test_brevo_backend_sends_both_versions():
    from core.services.brevo_backend import BrevoEmailBackend

    messages = [
        build_html_message(subject='A', html='<p>Bonjour <b>Marie</b></p>', to=['a@exemple.test']),
        EmailMessage(subject='B', body='Texte <seul>', to=['b@exemple.test']),
    ]
    sent = []
    backend = BrevoEmailBackend()
    backend.api_key = 'factice'
    # Remplace le client de l'API : aucun appel réseau possible.
    backend._api_instance = SimpleNamespace(
        send_transac_email=lambda payload: sent.append(payload) or SimpleNamespace(message_id='x'),
    )
    assert backend.send_messages(messages) == 2

    html, plain = sent
    assert html.text_content.strip() == 'Bonjour Marie'
    assert plain.text_content == 'Texte <seul>'
    assert '&lt;seul&gt;' in plain.html_content


def test_scenarios_send_nothing_for_real():
    """Garde-fou : les tests n'utilisent que la boîte en mémoire."""
    capture(scenarios.quote_sent)
    assert mail.outbox == []
