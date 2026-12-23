"""Tout style ou script inline public doit porter le nonce, sinon la CSP le bloque."""

import re

import pytest
from django.urls import reverse

PAGES = [
    "/",
    "/contact/",
    "/services/",
    "/nos-signatures/",
    "/simulateur/",
    "/simulateur/acse/",
    "/accounts/login/",
    "/accounts/password/reset/",
]


@pytest.mark.django_db
@pytest.mark.parametrize("chemin", PAGES)
def test_balises_inline_autorisees(client, chemin):
    reponse = client.get(chemin)
    assert reponse.status_code == 200

    page = reponse.content.decode()
    balises = re.findall(r"<(?:style|script)\b[^>]*>", page)
    # Les données JSON-LD ne sont pas exécutées : la CSP ne les concerne pas.
    executables = [b for b in balises if "application/ld+json" not in b]
    sans_nonce = [b for b in executables if not re.search(r'\bnonce="[^"]+"', b)]
    assert executables
    assert sans_nonce == []


def test_la_page_contact_est_couverte():
    assert reverse("leads:contact") in PAGES
