"""Outils des templates d'emails (voir ``templates/emails/base.html``)."""
from __future__ import annotations

from django import template
from django.conf import settings
from django.template.defaultfilters import floatformat
from django.utils.safestring import mark_safe
from django.utils.text import Truncator

from core.services.email_rendering import (
    html_to_text,
    inline_styles,
    prepare_rich_html,
    site_base_url,
)

register = template.Library()


@register.simple_tag
def email_brand() -> dict:
    """Coordonnées du studio, prises dans les réglages plutôt que recopiées."""
    branding = getattr(settings, 'INVOICE_BRANDING', {}) or {}
    site_url = site_base_url()
    return {
        'name': branding.get('name', "Trait d'Union Studio"),
        'address': branding.get('address', ''),
        'city': ' '.join(filter(None, (branding.get('zip_code'), branding.get('city')))),
        'region': branding.get('region', ''),
        'phone': branding.get('phone', ''),
        'email': branding.get('email', 'contact@traitdunion.studio'),
        'site_url': site_url,
        'site_label': site_url.split('://', 1)[-1],
    }


@register.filter
def email_inline(value):
    """Met en ligne les styles de la charte sur un HTML déjà échappé par le template."""
    return mark_safe(inline_styles(str(value)))  # nosec B308 B703


@register.filter
def email_rich(value):
    """Contenu HTML rédigé par l'équipe dans l'admin (source de confiance)."""
    return mark_safe(prepare_rich_html(str(value or '')))  # nosec B308 B703


@register.filter
def email_excerpt(value) -> str:
    """Premiers mots d'un contenu HTML, pour l'aperçu dans la boîte de réception."""
    return Truncator(' '.join(html_to_text(str(value or '')).split())).chars(110)


@register.filter
def email_money(value) -> str:
    """Montant en euros : ``2994.6`` devient ``2 994,60 €``."""
    amount = floatformat(value, '2g')
    return f'{amount}\u00a0€' if amount else ''
