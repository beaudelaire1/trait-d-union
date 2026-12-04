"""Sitemap configuration for SEO optimization.

Robust against DB hiccups: if portfolio/chroniques queries fail, we return an
empty list instead of a 500 to keep the sitemap accessible.
"""
import logging
from datetime import datetime, timezone as dt_tz

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from apps.portfolio.models import Project
from apps.chroniques.models import Article

logger = logging.getLogger(__name__)

# Date de dernière mise à jour significative du site (à mettre à jour manuellement lors de changements majeurs)
# Utilise datetime.timezone.utc (stdlib) — compatible Django 5.x ET 6.x
_SITE_LAST_MODIFIED = datetime(2026, 8, 22, tzinfo=dt_tz.utc)


class StaticViewSitemap(Sitemap):
    """Sitemap for static pages."""

    changefreq = 'monthly'

    def items(self):
        return [
            'pages:home',
            'pages:services',
            'pages:method',
            'simulateur:hub',
            'pages:faq',
            'pages:mentions_legales',
            'pages:confidentialite',
            'pages:cgv',
            'leads:contact',
            'resources:list',
            'chroniques:list',
            'portfolio:list',
        ]

    def location(self, item):
        return reverse(item)

    def lastmod(self, item):
        """Return the last modification date for static pages."""
        return _SITE_LAST_MODIFIED

    def priority(self, item):
        # Priorité maximale pour pages stratégiques SEO Guyane/Outre-Mer
        priorities = {
            'pages:home': 1.0,
            'pages:services': 0.95,
            'leads:contact': 0.95,
            'simulateur:hub': 0.90,
            'pages:method': 0.85,
            'pages:faq': 0.80,
            'portfolio:list': 0.85,
            'chroniques:list': 0.75,
            'resources:list': 0.50,
            'pages:mentions_legales': 0.20,
            'pages:confidentialite': 0.20,
            'pages:cgv': 0.20,
        }
        return priorities.get(item, 0.5)


class PortfolioSitemap(Sitemap):
    """Sitemap for portfolio projects."""

    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        try:
            return Project.objects.filter(is_published=True)
        except Exception:
            logger.exception("Sitemap portfolio generation failed; returning empty list")
            return []

    def lastmod(self, obj):
        return obj.updated_at


class ChroniquesSitemap(Sitemap):
    """Sitemap for blog articles (Chroniques TUS)."""

    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        try:
            return Article.objects.filter(is_published=True)
        except Exception:
            logger.exception("Sitemap chroniques generation failed; returning empty list")
            return []

    def lastmod(self, obj):
        return obj.updated_at


class SimulateurSitemap(Sitemap):
    """Outils du simulateur : pages d'entrée SEO à part entière.

    Liste dérivée des routes de l'app (hors endpoints techniques), pour qu'un
    nouvel outil soit indexé sans retoucher ce fichier.
    """

    changefreq = 'monthly'
    priority = 0.7
    _EXCLUDED = {'hub', 'report_submit', 'conformite-facture-check'}

    def items(self):
        from apps.simulateur.urls import urlpatterns
        return [
            f"simulateur:{p.name}" for p in urlpatterns
            if p.name and p.name not in self._EXCLUDED
        ]

    def location(self, item):
        return reverse(item)

    def lastmod(self, item):
        return _SITE_LAST_MODIFIED
