"""Le post-déploiement ne doit jamais réécrire une fiche déjà en ligne."""

import pytest
from django.core.management import call_command

from apps.portfolio.models import Project, StrategyPhase

FICHES = [
    ("seed_iteag", "iteag"),
    ("seed_eebc", "eebc-gestion"),
    ("seed_netexpress", "netexpress"),
    ("seed_weskaink", "weskaink"),
]


@pytest.mark.django_db
@pytest.mark.parametrize(("commande", "slug"), FICHES)
def test_si_absent_preserve_une_fiche_sans_phase(commande, slug):
    """Une fiche sans phase est un choix éditorial permis par l'admin."""
    Project.objects.create(
        title="Titre retouché", slug=slug, objective="Texte retouché", is_published=False
    )

    call_command(commande, "--si-absent")

    fiche = Project.objects.get(slug=slug)
    assert fiche.title == "Titre retouché"
    assert fiche.objective == "Texte retouché"
    assert fiche.is_published is False
    assert not StrategyPhase.objects.filter(project=fiche).exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("commande", "slug", "options"),
    [
        ("seed_iteag", "iteag", ["--sans-images"]),
        ("seed_eebc", "eebc-gestion", []),
        ("seed_netexpress", "netexpress", []),
        ("seed_weskaink", "weskaink", ["--sans-images"]),
    ],
)
def test_si_absent_cree_la_fiche_manquante(commande, slug, options):
    call_command(commande, "--si-absent", *options)

    assert StrategyPhase.objects.filter(project__slug=slug).exists()
