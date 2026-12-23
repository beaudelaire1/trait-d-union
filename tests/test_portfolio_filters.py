"""Filtres publics du portfolio et confidentialité des brouillons."""

import re

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.portfolio.models import Project, ProjectType
from tests.otp import force_login_verified

pytestmark = pytest.mark.django_db
HTMX = {"HTTP_HX_REQUEST": "true", "HTTP_HX_TARGET": "project-list"}


def creer(slug, type_projet, publie=True):
    return Project.objects.create(
        title=slug.upper(), slug=slug, project_type=type_projet, is_published=publie
    )


@pytest.fixture
def projets():
    creer("boutique", ProjectType.COMMERCE)
    creer("erp", ProjectType.OUTILS)
    creer("vitrine-brouillon", ProjectType.SITE, publie=False)


def filtres(page):
    return re.findall(r'hx-get="/nos-signatures/(?:\?type=([a-z]+))?"', page)


def test_chaque_filtre_affiche_reduit_la_liste(client, projets):
    page = client.get(reverse("portfolio:list")).content.decode()

    assert filtres(page) == ["", "commerce", "outils"]
    for valeur, slug in (("commerce", "boutique"), ("outils", "erp")):
        fragment = client.get(reverse("portfolio:list"), {"type": valeur}, **HTMX).content.decode()
        assert re.findall(r'href="/nos-signatures/([a-z-]+)/"', fragment) == [slug]
        assert "1 projet disponible" in fragment
        actif = re.search(r'id="filtre-(\w+)"[^>]*aria-current="true"', fragment)
        assert actif.group(1) == valeur


def test_un_brouillon_ne_fait_pas_apparaitre_sa_categorie(client, projets):
    assert "Sites vitrine" not in client.get(reverse("portfolio:list")).content.decode()

    Project.objects.filter(slug="vitrine-brouillon").update(is_published=True)
    assert "Sites vitrine" in client.get(reverse("portfolio:list")).content.decode()


def test_pas_de_filtre_pour_une_seule_categorie(client):
    creer("erp", ProjectType.OUTILS)
    assert filtres(client.get(reverse("portfolio:list")).content.decode()) == []


@pytest.mark.parametrize("valeur", ["systeme", '"><script>alert(1)</script>', "x" * 5000])
def test_une_valeur_inconnue_est_ignoree_et_jamais_reaffichee(client, projets, valeur):
    fragment = client.get(reverse("portfolio:list"), {"type": valeur}, **HTMX)

    assert fragment.status_code == 200
    assert "2 projets disponibles" in fragment.content.decode()
    assert valeur not in fragment.content.decode()


def test_un_brouillon_est_introuvable_pour_le_public(client, projets):
    url = reverse("portfolio:detail", args=["vitrine-brouillon"])
    assert client.get(url).status_code == 404

    # Une session staff ouverte sans code OTP ne suffit pas.
    staff = get_user_model().objects.create_user("staff", "staff@example.com", "x", is_staff=True)
    client.force_login(staff)
    assert client.get(url).status_code == 404


def test_un_brouillon_reste_visible_en_apercu_pour_le_staff_verifie(client, projets):
    staff = get_user_model().objects.create_user("staff", "staff@example.com", "x", is_staff=True)
    force_login_verified(client, staff)
    assert client.get(reverse("portfolio:detail", args=["vitrine-brouillon"])).status_code == 200


def test_un_client_connecte_ne_voit_pas_les_brouillons(client, projets):
    client.force_login(get_user_model().objects.create_user("client", "client@example.com", "x"))
    assert client.get(reverse("portfolio:detail", args=["vitrine-brouillon"])).status_code == 404
