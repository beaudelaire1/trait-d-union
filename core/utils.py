"""Utilitaires partagés pour le projet Trait d'Union Studio."""
from __future__ import annotations

import ipaddress
from decimal import Decimal

from django.conf import settings


def raw_media_storage():
    """Return a Cloudinary *raw* storage (resource_type='raw') when available.

    ``MediaCloudinaryStorage`` uses ``resource_type='image'`` and rejects
    non-image files (PDF, ZIP, DOCX …).  ``RawMediaCloudinaryStorage`` handles
    **any** file type.  When Cloudinary is not configured the default
    Django file-system storage is returned instead.

    Usage on a model field::

        file = models.FileField(upload_to='…', storage=raw_media_storage)
    """
    try:
        from cloudinary_storage.storage import RawMediaCloudinaryStorage
        return RawMediaCloudinaryStorage()
    except Exception:
        from django.core.files.storage import default_storage
        return default_storage


# Reverse proxies reach Django over loopback or the private Docker network.
# Override with settings.TRUSTED_PROXY_CIDRS if a CDN is put in front of the site.
DEFAULT_TRUSTED_PROXY_CIDRS = (
    '127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16',
    '::1/128', 'fc00::/7',
)


def _parse_ip(value: str):
    """Return an ip_address (IPv4-mapped IPv6 unwrapped), or None if invalid."""
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    return getattr(ip, 'ipv4_mapped', None) or ip


def get_client_ip(request) -> str:
    """Extract client IP from request, handling reverse proxies.

    🛡️ SECURITY: Single source of truth for IP extraction.
    - X-Forwarded-For is read from the RIGHT: each proxy appends the peer it
      saw, so only entries added by our own proxies can be believed. The first
      entries are whatever the client chose to send.
    - The header is ignored when the peer itself is not a trusted proxy.
    - Returns '' when request is None, '127.0.0.1' when no IP is parseable.
    """
    if request is None:
        return ''
    cidrs = getattr(settings, 'TRUSTED_PROXY_CIDRS', DEFAULT_TRUSTED_PROXY_CIDRS)
    trusted = [ipaddress.ip_network(cidr) for cidr in cidrs]

    client = _parse_ip(request.META.get('REMOTE_ADDR', '')) or ipaddress.ip_address('127.0.0.1')
    for hop in reversed(request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')):
        if not any(client in network for network in trusted):
            break
        previous = _parse_ip(hop)
        if previous is None:
            break
        client = previous
    return str(client)


def num2words_fr(value: Decimal) -> str:
    """Convertit un montant décimal en toutes lettres (français).

    Utilise ``num2words`` si disponible, sinon retourne la valeur
    formatée en français (virgule comme séparateur décimal).
    """
    try:
        from num2words import num2words
        return num2words(value, lang='fr')
    except ImportError:
        return str(value).replace(".", ",")
