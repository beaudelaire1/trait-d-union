"""Les emails de contact reprennent toutes les coordonnées transmises."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from apps.leads.models import Lead
from apps.leads.services import EmailService


@pytest.fixture
def lead(db):
    return Lead.objects.create(
        name='Marie Exemple', email='marie@exemple.test', message='Bonjour, un projet de site.',
        phone='+594694000000', existing_url='https://ancien.exemple.test',
        attachment='leads/attachments/cahier.pdf',
    )


def _html(send, lead):
    with patch('apps.leads.services._send_email', return_value=True) as sender:
        send(lead)
    return sender.call_args.args[3]


def test_confirmation_repeats_what_the_prospect_sent(lead):
    html = _html(EmailService.send_confirmation_email, lead)

    assert str(lead.phone) in html
    assert 'https://ancien.exemple.test' in html
    assert f'LEAD-{lead.pk}' in html


def test_admin_notification_has_phone_and_attachment(lead):
    html = _html(EmailService.send_admin_notification, lead)

    assert str(lead.phone) in html
    assert 'cahier.pdf' in html
