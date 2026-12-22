"""Règle d'accès unique au back-office : staff actif ET vérifié par OTP."""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.urls import reverse


def is_verified_staff(user) -> bool:
    return user.is_active and user.is_staff and user.is_verified()


def redirect_to_admin_login(request):
    return redirect_to_login(request.get_full_path(), reverse('admin:login'))


def verified_staff_required(view_func):
    """Remplace ``staff_member_required`` pour les vues hors de l'URL admin.

    ``staff_member_required`` ne regarde que ``is_staff`` et accepte donc une
    session ouverte sans code OTP par ``/accounts/login/``.
    """
    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if not is_verified_staff(request.user):
            return redirect_to_admin_login(request)
        return view_func(request, *args, **kwargs)
    return wrapper
