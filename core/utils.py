"""Utilitaires partagés pour le projet Trait d'Union Studio."""
from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP

# Signatures binaires attendues par extension (🛡️ anti-usurpation de type).
_FILE_MAGIC = {
    '.pdf': (b'%PDF',),
    '.png': (b'\x89PNG\r\n\x1a\n',),
    '.jpg': (b'\xff\xd8\xff',),
    '.jpeg': (b'\xff\xd8\xff',),
    '.gif': (b'GIF87a', b'GIF89a'),
    '.webp': (b'RIFF',),
    '.zip': (b'PK\x03\x04', b'PK\x05\x06'),
    '.docx': (b'PK\x03\x04',),
    '.xlsx': (b'PK\x03\x04',),
    '.doc': (b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1',),
    '.xls': (b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1',),
}
_SVG_DANGER = re.compile(rb'<script|javascript:|\son[a-z]+\s*=|<foreignobject', re.IGNORECASE)


def validate_file_magic(uploaded_file, ext: str) -> bool:
    """Vérifie que le contenu d'un fichier téléversé correspond à son extension.

    Les SVG sont du texte : on exige une balise <svg> et on refuse tout
    script ou gestionnaire d'événement (XSS stocké à l'ouverture du fichier).
    Une extension inconnue est refusée. Le curseur du fichier est rembobiné.
    """
    ext = (ext or '').lower()
    try:
        uploaded_file.seek(0)
        head = uploaded_file.read(2048 if ext != '.svg' else 512 * 1024)
    finally:
        try:
            uploaded_file.seek(0)
        except Exception:
            pass
    if not head:
        return False
    if ext == '.svg':
        return b'<svg' in head.lower() and not _SVG_DANGER.search(head)
    signatures = _FILE_MAGIC.get(ext)
    if not signatures:
        return False
    if ext == '.webp':
        return head.startswith(b'RIFF') and head[8:12] == b'WEBP'
    return any(head.startswith(sig) for sig in signatures)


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


def get_client_ip(request) -> str:
    """Extract client IP from request, handling reverse proxies.

    🛡️ SECURITY: Single source of truth for IP extraction.
    - Only trusts the FIRST entry in X-Forwarded-For
    - Truncates to 45 chars (IPv6 max length)
    - Rejects characters that shouldn't appear in an IP address
    - Returns '127.0.0.1' when request is None or IP is unparseable
    """
    if request is None:
        return ''
    forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded_for:
        ip = forwarded_for.split(',')[0].strip()
    else:
        ip = request.META.get('REMOTE_ADDR', '')
    # Sanitize: max 45 chars (IPv6 max length), strip whitespace, no special chars
    ip = ip.strip()[:45]
    # Remove any characters that shouldn't be in an IP address
    if ip and not all(c in '0123456789abcdefABCDEF.:' for c in ip):
        ip = request.META.get('REMOTE_ADDR', '127.0.0.1')[:45]
    return ip or '127.0.0.1'


def num2words_fr(value: Decimal) -> str:
    """Convertit un nombre décimal en toutes lettres (français).

    La partie décimale est traitée comme un nombre à deux chiffres. Cette
    fonction reste générique ; pour un montant monétaire, utiliser
    ``amount_to_words_fr``.
    """
    try:
        from num2words import num2words

        amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        sign = "moins " if amount < 0 else ""
        amount = abs(amount)

        integer_part = int(amount)
        decimal_part = int((amount - Decimal(integer_part)) * 100)

        integer_words = num2words(integer_part, lang='fr')
        if decimal_part == 0:
            return f"{sign}{integer_words}"

        if decimal_part < 10:
            decimal_words = f"zéro {num2words(decimal_part, lang='fr')}"
        else:
            decimal_words = num2words(decimal_part, lang='fr')

        return f"{sign}{integer_words} virgule {decimal_words}"
    except ImportError:
        return str(value).replace(".", ",")


def amount_to_words_fr(value: Decimal) -> str:
    """Convertit un montant en euros et centimes, sans notation « virgule ».

    Exemples :
    - 24.48 -> « vingt-quatre euros et quarante-huit centimes »
    - 1.01  -> « un euro et un centime »
    - 50.00 -> « cinquante euros »
    """
    amount = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    negative = amount < 0
    amount = abs(amount)

    euros = int(amount)
    centimes = int((amount - Decimal(euros)) * 100)

    try:
        from num2words import num2words

        euro_words = num2words(euros, lang='fr')
        result = f"{euro_words} euro{'s' if euros != 1 else ''}"

        if centimes:
            centime_words = num2words(centimes, lang='fr')
            result += f" et {centime_words} centime{'s' if centimes != 1 else ''}"

        return f"moins {result}" if negative else result
    except ImportError:
        formatted = f"{amount:.2f}".replace('.', ',')
        return f"moins {formatted} euros" if negative else f"{formatted} euros"
