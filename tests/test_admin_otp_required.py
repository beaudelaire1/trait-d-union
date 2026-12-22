"""La 2FA est exigée sur tout le back-office, sous l'URL admin et en dehors."""
from urllib.parse import quote

import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import URLPattern, get_resolver
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice

from tests.otp import force_login_verified

PREFIX = '/tus-gestion-secure/'
LOGIN = PREFIX + 'login/'
PASSWORD = 'a-long-strong-password-123'
EXEMPT = {PREFIX + 'totp-qr/', PREFIX + 'totp-verify/', PREFIX + 'session-ping/'}
PAGES = [
    'dashboard/', 'emails/', 'emails/compose/', 'emails/bulk/',
    'messaging/', 'messaging/prospects/', 'messaging/campaigns/',
    'messaging/templates/', 'diagnostic/', 'diagnostic/numerique/',
    'diagnostic/terrain/',
]


def _paths(patterns, base='/'):
    """Chemins concrets de toutes les routes (identifiants fictifs)."""
    for entry in patterns:
        if getattr(entry, 'app_name', None) == 'admin':
            continue  # admin.site.urls : déjà couvert par OTPAdminSite
        path = base + str(entry.pattern).replace('<int:pk>', '999999').replace('<int:quote_id>', '999999')
        if isinstance(entry, URLPattern):
            yield path
        else:
            yield from _paths(entry.url_patterns, path)


ALL_PATHS = list(_paths(get_resolver().url_patterns))

# Vues du staff montées hors de l'URL admin : protégées une à une par
# ``verified_staff_required``.
BUSINESS_ROUTES = [
    '/devis/telecharger/999999/',
    '/devis/admin/999999/',
    '/devis/service/999999/',
    '/devis/admin/quote/999999/generate-pdf/',
    '/factures/create/999999/',
    '/factures/download/999999/',
    '/factures/archive/',
]
TINYMCE_ROUTES = sorted(path for path in ALL_PATHS if path.startswith('/tinymce/'))
OUTSIDE_ROUTES = BUSINESS_ROUTES + TINYMCE_ROUTES

INTERNAL_ROUTES = sorted(
    path for path in ALL_PATHS
    if path.startswith(PREFIX) and path not in EXEMPT
)


def _token(device):
    totp = TOTP(device.bin_key, device.step, device.t0, device.digits, device.drift)
    return str(totp.token()).zfill(device.digits)


def _is_login_redirect(response):
    return response.status_code == 302 and response['Location'].startswith(LOGIN)


@pytest.fixture(autouse=True)
def _clear_cache():
    """Les limites de débit par IP ne doivent pas fuir d'un test à l'autre."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def staff(db):
    return get_user_model().objects.create_superuser(
        username='otp_required', email='otp@test.com', password=PASSWORD,
    )


def test_route_inventory():
    """Garde-fou : le parcours de l'URLconf trouve bien les quatre modules."""
    assert not [path for path in INTERNAL_ROUTES if '<' in path]
    for module in ('dashboard/', 'emails/', 'messaging/', 'diagnostic/'):
        assert PREFIX + module in INTERNAL_ROUTES
    assert PREFIX + 'emails/api/templates/999999/' in INTERNAL_ROUTES
    assert PREFIX + 'messaging/api/send/' in INTERNAL_ROUTES
    assert set(BUSINESS_ROUTES) <= set(ALL_PATHS)
    assert TINYMCE_ROUTES


@pytest.mark.django_db
@pytest.mark.parametrize('method', ['get', 'post'])
@pytest.mark.parametrize('path', INTERNAL_ROUTES + OUTSIDE_ROUTES)
def test_anonymous_is_redirected(client, path, method):
    response = getattr(client, method)(path)
    assert _is_login_redirect(response)


@pytest.mark.django_db
@pytest.mark.parametrize('method', ['get', 'post'])
@pytest.mark.parametrize('path', INTERNAL_ROUTES + OUTSIDE_ROUTES)
def test_unverified_staff_is_redirected(client, staff, path, method):
    client.force_login(staff)
    response = getattr(client, method)(path)
    assert response.status_code == 302
    assert response['Location'] == f'{LOGIN}?next={path}'


@pytest.mark.django_db
@pytest.mark.parametrize('path', INTERNAL_ROUTES + BUSINESS_ROUTES)
def test_verified_staff_passes(client, staff, path):
    """Un 404/405 vient de la vue elle-même : le contrôle 2FA est franchi."""
    force_login_verified(client, staff)
    response = client.get(path)
    assert not _is_login_redirect(response)
    assert response.status_code in {200, 302, 404, 405}


@pytest.mark.django_db
@pytest.mark.parametrize('page', PAGES)
def test_verified_staff_sees_pages(client, staff, page):
    force_login_verified(client, staff)
    assert client.get(PREFIX + page).status_code == 200


@pytest.mark.django_db
def test_public_quote_page_stays_open(client):
    """Le contrôle ne déborde pas sur les pages publiques du même module."""
    assert client.get('/devis/nouveau/').status_code == 200


@pytest.mark.django_db
def test_verified_non_staff_is_redirected(client, user):
    force_login_verified(client, user)
    assert _is_login_redirect(client.get(PREFIX + 'dashboard/'))


@pytest.mark.django_db
def test_query_string_is_kept_in_next(client, staff):
    client.force_login(staff)
    response = client.get(PREFIX + 'messaging/prospects/?status=new&q=a')
    expected = quote(PREFIX + 'messaging/prospects/?status=new&q=a', safe='/')
    assert response['Location'] == f'{LOGIN}?next={expected}'


@pytest.mark.django_db
def test_exempt_routes_stay_reachable_without_otp(client, staff):
    client.force_login(staff)
    assert client.get(LOGIN).status_code == 200  # pas de boucle de redirection
    assert client.get(PREFIX + 'session-ping/').status_code == 204
    credentials = {'username': staff.username, 'password': PASSWORD}
    assert client.post(PREFIX + 'totp-qr/', credentials).status_code == 200
    # Sans code : refus de la vue elle-même, pas une redirection.
    assert client.post(PREFIX + 'totp-verify/', credentials).status_code == 400


@pytest.mark.django_db
def test_jsi18n_is_left_to_the_admin_site(client, staff):
    """Exemptée du middleware ; ``OTPAdminSite`` y fait son propre contrôle."""
    force_login_verified(client, staff)
    assert client.get(PREFIX + 'jsi18n/').status_code == 200


@pytest.mark.django_db
def test_allauth_session_needs_otp_then_returns_to_page(client, staff):
    """Le scénario d'origine : /accounts/login/ ouvre une session sans OTP."""
    EmailAddress.objects.create(
        user=staff, email=staff.email, verified=True, primary=True,
    )
    device = TOTPDevice.objects.create(user=staff, name='app', confirmed=True)
    client.post('/accounts/login/', {'login': staff.email, 'password': PASSWORD})
    assert client.session['_auth_user_id'] == str(staff.pk)

    target = PREFIX + 'dashboard/'
    response = client.get(target)
    assert response['Location'] == f'{LOGIN}?next={target}'

    response = client.post(response['Location'], {
        'username': staff.username, 'password': PASSWORD, 'next': target,
        'otp_token': _token(device),
    })
    assert response.status_code == 302
    assert response['Location'] == target
    assert client.get(target).status_code == 200


@pytest.mark.django_db
def test_first_enrolment_opens_the_back_office(client, staff):
    """Un staff sans appareil peut s'enrôler, puis atteint les pages protégées."""
    client.force_login(staff)
    assert _is_login_redirect(client.get(PREFIX + 'dashboard/'))

    credentials = {'username': staff.username, 'password': PASSWORD}
    client.post(PREFIX + 'totp-qr/', credentials)
    device = TOTPDevice.objects.get(user=staff)
    response = client.post(
        PREFIX + 'totp-verify/', {**credentials, 'token': _token(device)},
    )
    assert response.status_code == 200
    assert client.get(PREFIX + 'dashboard/').status_code == 200
    assert client.get('/factures/archive/').status_code == 200


@pytest.mark.django_db
def test_password_alone_never_reveals_an_active_factor(client, staff):
    """Sans cela, le mot de passe suffirait à recréer le second facteur."""
    TOTPDevice.objects.create(user=staff, name='app', confirmed=True)
    response = client.post(
        PREFIX + 'totp-qr/', {'username': staff.username, 'password': PASSWORD},
    )
    assert response.status_code == 409
    assert response['Content-Type'] == 'application/json'
