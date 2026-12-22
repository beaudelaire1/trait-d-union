"""Insère le projet portfolio « WESKA INK » — boutique de tatouages temporaires.

Usage :
    python manage.py seed_weskaink                # créé / met à jour
    python manage.py seed_weskaink --si-absent    # ne crée que si la fiche manque
    python manage.py seed_weskaink --clear        # supprime le projet
    python manage.py seed_weskaink --sans-images  # ne réattache pas les captures

Contenu relevé sur la branche ``main`` du dépôt beaudelaire1/weska_-ink
(décembre 2026) : neuf applications Django, ≈ 9 400 lignes de Python
applicatif hors migrations et tests, 105 gabarits, 227 fonctions de test
sur 17 modules, dont un parcours de bout en bout sous Playwright.

Idempotent : la commande s'appuie sur le slug ``weskaink``. Relancée, elle
met à jour les contenus sans créer de doublon ; ``--clear`` supprime
proprement (et avec lui les phases de stratégie en cascade).

Les captures vivent dans ``assets/weskaink/`` à côté de cette commande —
prises sur https://weska-ink.fr en production. Elles sont réécrites dans le
stockage de médias à chaque exécution, afin que la production (Cloudinary)
les reçoive comme le développement (disque local).
"""

from __future__ import annotations

from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand
from django.db import transaction


SLUG = "weskaink"
PROJECT_URL = "https://weska-ink.fr"
ASSETS_DIR = Path(__file__).resolve().parent / "assets" / "weskaink"

# Champ image → fichier source dans ASSETS_DIR
IMAGES = {
    "thumbnail": "weskaink-thumbnail.webp",
    "image_ch02": "weskaink-ch02.webp",
    "image_ch03": "weskaink-ch03.webp",
    "image_ch04": "weskaink-ch04.webp",
}


class Command(BaseCommand):
    help = "Crée (ou met à jour) le projet portfolio « WESKA INK »."

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear", action="store_true",
            help="Supprime le projet (et ses phases / images).",
        )
        parser.add_argument(
            "--si-absent", action="store_true",
            help=(
                "Ne fait rien si la fiche existe déjà. Mode du post-déploiement : "
                "le premier déploiement publie l'étude de cas, les suivants "
                "laissent intactes les retouches faites depuis l'admin."
            ),
        )
        parser.add_argument(
            "--sans-images", action="store_true",
            help="Ne réattache pas les captures (contenu textuel seulement).",
        )

    # La fiche, ses captures et ses phases arrivent ensemble ou pas du tout :
    # une capture qui échoue à l'envoi ne doit pas laisser une fiche vide que
    # « --si-absent » figerait ensuite à chaque déploiement.
    @transaction.atomic
    def handle(self, *args, **options):
        from apps.portfolio.models import (
            Project,
            ProjectType,
            StrategyPhase,
            StrategyPhaseIcon,
        )

        if options["clear"]:
            qs = Project.objects.filter(slug=SLUG)
            count = qs.count()
            qs.delete()
            self.stdout.write(self.style.SUCCESS(
                f"[OK] {count} projet(s) supprimé(s) (slug={SLUG!r})."
            ))
            return

        if options["si_absent"]:
            existante = Project.objects.filter(slug=SLUG).first()
            # Une fiche sans phase est le résidu d'un passage interrompu : on
            # ne s'abstient que devant une étude de cas effectivement montée.
            if existante is not None and StrategyPhase.objects.filter(project=existante).exists():
                self.stdout.write(
                    f"[--] Fiche « {SLUG} » déjà présente : rien à faire (--si-absent)."
                )
                return
            if existante is not None:
                self.stdout.write(self.style.WARNING(
                    f"[!!] Fiche « {SLUG} » présente mais sans phase — passage "
                    "précédent interrompu. Réécriture."
                ))

        # ── Identité projet ──────────────────────────────────────────
        defaults = dict(
            title="WESKA INK",
            project_type=ProjectType.COMMERCE,
            client_name="WESKA INK — tatouages temporaires, Guyane française",
            url=PROJECT_URL,
            objective=(
                "<p>WESKA INK dessine des tatouages temporaires à poser "
                "soi-même : des motifs botaniques, célestes et à lignes libres, "
                "vendus à l'unité depuis la Guyane. La marque avait sa charte, "
                "sa signature — <em>« Change de style, pas de peau. »</em> — et "
                "ses premiers motifs. Il lui manquait l'outil pour vendre.</p>"
                "<p>Une boutique en ligne seule n'aurait pas suffi. La marque "
                "vend aussi en direct, sur des stands et au comptoir, avec le "
                "même stock. Deux outils séparés, c'est deux inventaires qui "
                "divergent dès le premier marché, et une cliente qui paie en "
                "ligne un motif vendu la veille sur un stand.</p>"
                "<p><strong>La commande :</strong> une boutique fidèle à la "
                "charte, une caisse pour la vente en direct, un seul stock pour "
                "les deux, la facturation et l'espace client — le tout "
                "exploitable par la marque elle-même, sans développeur pour "
                "ajouter un motif ou changer un prix.</p>"
            ),
            solution=(
                "<p>Le défi n'était pas d'afficher un catalogue. Il était de "
                "garantir qu'un motif payé est un motif disponible, quel que "
                "soit le canal par lequel il part, et que chaque euro encaissé "
                "se retrouve sur une facture juste.</p>"
                "<ul>"
                "<li><strong>Un stock, deux canaux.</strong> Boutique et caisse "
                "décrémentent le même stock dans une transaction verrouillée. "
                "Une commande en ligne réserve ses articles le temps du "
                "paiement, et une tâche de fond les rend si le paiement "
                "n'aboutit pas. Un test lance des réservations concurrentes "
                "sur PostgreSQL pour le prouver.</li>"
                "<li><strong>Le serveur fait foi, pas le navigateur.</strong> "
                "Le montant Stripe Checkout est recalculé côté serveur, puis "
                "revérifié à la réception du webhook signé. Chaque événement est "
                "traité une seule fois, même rejoué ; un écart de montant ou une "
                "commande inconnue lève une alerte à rapprocher, jamais une "
                "validation silencieuse.</li>"
                "<li><strong>Une facturation qui ne se réécrit pas.</strong> "
                "Factures et avoirs suivent deux séquences distinctes, figent "
                "une copie des données vendeur et client, et sortent en PDF. "
                "Une correction passe par un avoir, plafonné au montant restant. "
                "L'émission est bloquée tant que les mentions obligatoires "
                "manquent.</li>"
                "<li><strong>La charte comme contrainte technique.</strong> Les "
                "six couleurs de la marque vivent dans un seul fichier de "
                "variables, partagé par la boutique, l'espace client, la caisse "
                "et les e-mails. Les polices sont servies par le site lui-même : "
                "aucun appel à Google Fonts.</li>"
                "<li><strong>Aucun framework JavaScript.</strong> HTMX pour les "
                "filtres et le panier, rendu serveur pour le reste, "
                "bibliothèques front embarquées et versionnées dans le dépôt.</li>"
                "</ul>"
            ),
            strategy=(
                "<p>Une boutique qui encaisse ne se livre pas sur une "
                "impression de bon fonctionnement : chaque flux d'argent ou de "
                "stock a été écrit, testé, puis contrôlé en intégration "
                "continue avant d'être mis en ligne.</p>"
                "<p>La charte graphique a fait l'objet d'un contrôle point par "
                "point, consigné dans le dépôt : ce qui était conforme, ce qui "
                "ne l'était pas, et ce qui a été corrigé. La marque reçoit le "
                "code, sa documentation d'exploitation et l'historique de "
                "chaque décision.</p>"
            ),
            result=(
                "<p>La boutique est en production sur "
                "<strong>weska-ink.fr</strong> : quinze motifs en ligne, retrait "
                "gratuit en Guyane, paiement par carte. Les produits, prix, "
                "stocks et photos se gèrent depuis l'espace de gestion, sans "
                "développeur.</p>"
                "<ul>"
                "<li><strong>Neuf applications métier</strong> — catalogue, "
                "commandes, paiements, stock, caisse, facturation, espace "
                "client, gestion, socle commun — pour ≈ 9 400 lignes de "
                "Python applicatif et 105 gabarits.</li>"
                "<li><strong>227 fonctions de test sur 17 modules</strong>, "
                "exécutées sur PostgreSQL à chaque envoi, dont un parcours "
                "d'achat de bout en bout piloté par Playwright. La couverture "
                "des services — là où vivent l'argent et le stock — ne peut pas "
                "descendre sous 85 % sans faire échouer la livraison.</li>"
                "<li><strong>Une intégration continue qui bloque.</strong> "
                "Ruff, audit des dépendances verrouillées par hachage, "
                "migrations à jour, contrôles de déploiement Django en mode "
                "strict, construction et vérification des images Docker.</li>"
                "<li><strong>Accessibilité mesurée :</strong> aucune erreur "
                "axe-core sur quatorze pages, sur ordinateur comme sur "
                "mobile.</li>"
                "<li><strong>Exploitation reprenable.</strong> Hébergement "
                "Coolify, supervision par une route de santé, tâches de fond "
                "journalisées avec alerte après trois échecs, sauvegarde "
                "quotidienne chiffrée de la base et des photos vers Cloudflare "
                "R2 en Union européenne, restauration vérifiée.</li>"
                "<li><strong>RGPD tenu par le code :</strong> export et "
                "suppression du compte par la cliente, durées de conservation "
                "appliquées automatiquement, factures conservées sans "
                "coordonnées après effacement.</li>"
                "</ul>"
            ),
            technologies=[
                "Django 5.2",
                "Python 3.13",
                "PostgreSQL 17",
                "HTMX",
                "Stripe Checkout",
                "ReportLab (PDF)",
                "django-axes",
                "Cloudflare Turnstile",
                "Cloudflare R2",
                "Sentry",
                "Playwright",
                "Docker / Coolify",
                "GitHub Actions",
            ],
            is_featured=True,
            is_published=True,
        )

        project, created = Project.objects.update_or_create(slug=SLUG, defaults=defaults)
        verb = "créé" if created else "mis à jour"
        self.stdout.write(self.style.SUCCESS(
            f"[OK] Projet « {project.title} » {verb} (slug={project.slug})."
        ))

        # ── Captures (miniature + Ch.02 / Ch.03 / Ch.04) ─────────────
        if options["sans_images"]:
            self.stdout.write("[--] Captures ignorées (--sans-images).")
        else:
            self._attacher_images(project)

        # ── Phases de stratégie (Ch.03 timeline) ─────────────────────
        phases = [
            {
                "phase_label": "Phase 1 · Cadrage",
                "title": "Partir de la charte et des canaux de vente",
                "icon": StrategyPhaseIcon.MEETING,
                "description": (
                    "Charte graphique, vente en ligne et en direct, retrait en "
                    "Guyane : le périmètre a été fixé avec la marque avant la "
                    "première ligne de code, y compris ce qui restait hors "
                    "champ — fidélité, promotions, remboursement partiel."
                ),
                "order": 1,
            },
            {
                "phase_label": "Phase 2 · Architecture",
                "title": "Un seul stock, une seule source de vérité",
                "icon": StrategyPhaseIcon.DATABASE,
                "description": (
                    "Neuf applications Django sur une base PostgreSQL. Boutique "
                    "et caisse passent par les mêmes services de stock, "
                    "verrouillés en transaction : aucun canal ne peut vendre ce "
                    "que l'autre vient d'encaisser."
                ),
                "order": 2,
            },
            {
                "phase_label": "Phase 3 · Design",
                "title": "Appliquer la charte, point par point",
                "icon": StrategyPhaseIcon.DESIGN,
                "description": (
                    "Palette réduite aux six couleurs de la marque, typographies "
                    "Cormorant Garamond et Inter servies localement, motifs au "
                    "trait cuivre. Chaque écart à la charte a été relevé, "
                    "corrigé et consigné."
                ),
                "order": 3,
            },
            {
                "phase_label": "Phase 4 · Paiement & sécurité",
                "title": "Encaisser sans faire confiance au navigateur",
                "icon": StrategyPhaseIcon.SECURITY,
                "description": (
                    "Stripe Checkout côté serveur, webhook signé et idempotent, "
                    "verrouillage des connexions après cinq échecs, "
                    "Cloudflare Turnstile sur les formulaires publics, "
                    "configuration refusée en production si un secret manque."
                ),
                "order": 4,
            },
            {
                "phase_label": "Phase 5 · Mise en production",
                "title": "Livrer, superviser, sauvegarder",
                "icon": StrategyPhaseIcon.DEPLOY,
                "description": (
                    "Déploiement Coolify décrit par un fichier Compose lisible, "
                    "route de santé pour la surveillance externe, sauvegarde "
                    "chiffrée quotidienne avec restauration vérifiée. La "
                    "procédure complète est remise à la marque."
                ),
                "order": 5,
            },
        ]

        StrategyPhase.objects.filter(project=project).delete()
        for phase_data in phases:
            StrategyPhase.objects.create(project=project, **phase_data)

        self.stdout.write(self.style.SUCCESS(
            f"[OK] {len(phases)} phases de stratégie créées."
        ))

        # ── Invalidation du cache home (compteur portfolio) ──────────
        try:
            from django.core.cache import cache
            cache.delete("homepage_portfolio_count")
        except Exception:  # pragma: no cover
            pass

        self.stdout.write("\nProjet visible sur :")
        self.stdout.write(self.style.MIGRATE_HEADING(
            f"  http://localhost:8000/nos-signatures/{project.slug}/"
        ))

    # ──────────────────────────────────────────────────────────────────
    def _attacher_images(self, project) -> None:
        """Réécrit les captures dans le stockage de médias configuré."""
        attachees = 0
        for champ, nom_fichier in IMAGES.items():
            source = ASSETS_DIR / nom_fichier
            if not source.exists():
                self.stdout.write(self.style.WARNING(
                    f"[!!] Capture absente, champ {champ} laissé vide : {source}"
                ))
                continue
            fichier = getattr(project, champ)
            # Sans suppression préalable, le stockage suffixe le nom à chaque
            # exécution et accumule les doublons.
            if fichier:
                fichier.delete(save=False)
            with source.open("rb") as f:
                fichier.save(nom_fichier, File(f), save=False)
            attachees += 1
        if attachees:
            project.save()
            self.stdout.write(self.style.SUCCESS(
                f"[OK] {attachees} capture(s) attachée(s)."
            ))
