"""L'inscription publique est fermée : les comptes sont créés par l'équipe."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from allauth.account.models import EmailAddress
from allauth.socialaccount.adapter import get_adapter as get_social_adapter
from django.core import mail
from django.core.cache import cache

pytestmark = pytest.mark.django_db

SIGNUP_URL = '/accounts/signup/'
PASSWORD = 'Fact1ce!Pass-2026'


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    cache.clear()
    yield
    cache.clear()


def test_signup_post_creates_no_account_and_sends_no_email(client, django_user_model):
    response = client.post(SIGNUP_URL, {
        'email': 'nouveau@exemple.test', 'password1': PASSWORD, 'password2': PASSWORD,
    })
    assert not django_user_model.objects.exists()
    assert not EmailAddress.objects.exists()
    assert mail.outbox == []
    assert 'account/signup_closed.html' in [t.name for t in response.templates]


def test_signup_page_explains_and_offers_a_way_forward(client):
    html = client.get(SIGNUP_URL).content.decode()
    assert 'Les inscriptions sont fermées' in html
    assert 'href="/accounts/login/"' in html
    assert 'href="/contact/"' in html
    assert 'name="password1"' not in html


def test_social_signup_is_closed_too(rf):
    request = rf.get('/')
    assert get_social_adapter(request).is_open_for_signup(request, sociallogin=None) is False


def test_invited_client_can_still_log_in_and_reset_password(client, django_user_model):
    """Le compte est créé par l'équipe, adresse déjà vérifiée."""
    from apps.clients.services import create_client_account

    with patch('core.tasks._is_qcluster_running', return_value=False):
        create_client_account(email='marie@exemple.test', full_name='Marie Exemple')
    user = django_user_model.objects.get(email='marie@exemple.test')
    assert EmailAddress.objects.get(user=user).verified

    mail.outbox = []
    client.post('/accounts/password/reset/', {'email': user.email})
    assert [m.to for m in mail.outbox] == [[user.email]]

    user.set_password(PASSWORD)
    user.save()
    client.post('/accounts/login/', {'login': user.email, 'password': PASSWORD})
    assert client.session.get('_auth_user_id') == str(user.pk)
