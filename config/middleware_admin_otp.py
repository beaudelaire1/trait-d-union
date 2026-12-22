"""🛡️ Exige la 2FA sur tout ce qui est monté sous l'URL de l'admin.

``OTPAdminSite`` ne protège que ses propres vues (``admin.site.urls``). Les
pages internes montées à côté (dashboard, emails, messaging, diagnostic) ne
vérifiaient que ``is_staff`` : une session ouverte par ``/accounts/login/``,
sans code OTP, suffisait pour y accéder.

La protection porte sur le préfixe et non sur une liste de vues : une route
ajoutée plus tard sous l'admin est protégée d'office. Seules les routes de
``EXEMPT_VIEW_NAMES`` échappent au contrôle.

À placer APRÈS ``OTPMiddleware``, qui fournit ``user.is_verified()``.
"""
from django.contrib.auth.views import redirect_to_login
from django.urls import reverse

# Routes nécessaires pour se connecter, enrôler un appareil ou se déconnecter.
# Chacune fait son propre contrôle d'accès.
EXEMPT_VIEW_NAMES = frozenset({
    'admin:login',
    'admin:logout',
    'admin:jsi18n',
    'admin_totp_qr',
    'admin_totp_verify',
    'session_ping',
})


class AdminOTPRequiredMiddleware:
    """Redirige vers la connexion admin tout accès sans staff vérifié par OTP."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not request.path_info.startswith(reverse('admin:index')):
            return None
        if request.resolver_match.view_name in EXEMPT_VIEW_NAMES:
            return None

        user = request.user
        if user.is_active and user.is_staff and user.is_verified():
            return None

        return redirect_to_login(request.get_full_path(), reverse('admin:login'))
