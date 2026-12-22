"""Adaptations de django-allauth."""
from __future__ import annotations

from allauth.account.adapter import DefaultAccountAdapter


class InvitationOnlyAccountAdapter(DefaultAccountAdapter):
    """Les comptes clients sont créés par l'équipe, jamais par le visiteur.

    L'adaptateur social d'allauth interroge aussi cette méthode : une connexion
    via un réseau social ne peut donc pas créer de compte non plus.
    """

    def is_open_for_signup(self, request) -> bool:
        return False
