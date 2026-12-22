"""Rendu des emails : styles en ligne, contenu rédigé, version texte.

Tous les emails du site étendent ``templates/emails/base.html``. Les templates
restent du HTML simple (``<p>``, ``<h1>``, ``<ul>``...) : les styles, que les
messageries n'acceptent de façon fiable qu'en ligne, sont ajoutés au rendu par
``inline_styles`` (filtre ``email_inline`` du template de base).
"""
from __future__ import annotations

import colorsys
import logging
import re
from typing import Optional

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

DEFAULT_SITE_URL = 'https://traitdunion.studio'

# Polices du site (tailwind.config.js), suivies de polices présentes partout.
FONT_BODY = "'DM Sans','Segoe UI',Helvetica,Arial,sans-serif"
FONT_DISPLAY = "'Plus Jakarta Sans','Segoe UI',Helvetica,Arial,sans-serif"

INK = '#07080A'      # tus-black
TEXT = '#2B3040'
MUTED = '#5B6275'
LINE = '#DFE3EC'
BLUE = '#0B2DFF'     # tus-blue
GREEN = '#15803D'    # tus-green assombri pour rester lisible sur fond clair
PANEL = '#F6F7FB'    # tus-white

STYLES = {
    'h1': f'margin:0 0 20px;font-family:{FONT_DISPLAY};font-size:26px;line-height:1.25;'
          f'font-weight:700;color:{INK};',
    'h2': f'margin:28px 0 12px;font-family:{FONT_DISPLAY};font-size:18px;line-height:1.35;'
          f'font-weight:700;color:{INK};',
    'h3': f'margin:24px 0 8px;font-family:{FONT_DISPLAY};font-size:16px;line-height:1.4;'
          f'font-weight:700;color:{INK};',
    'p': f'margin:0 0 16px;font-family:{FONT_BODY};font-size:16px;line-height:1.6;color:{TEXT};',
    'ul': f'margin:0 0 16px;padding:0 0 0 22px;font-family:{FONT_BODY};font-size:16px;'
          f'line-height:1.6;color:{TEXT};',
    'li': 'margin:0 0 6px;',
    'strong': f'font-weight:700;color:{INK};',
    'a': f'color:{BLUE};text-decoration:underline;',
    'hr': f'border:0;border-top:1px solid {LINE};margin:24px 0;',
    'img': 'max-width:100%;height:auto;border:0;',
}
STYLES['ol'] = STYLES['ul']
STYLES['b'] = STYLES['strong']

CLASS_STYLES = {
    'em-muted': f'font-size:14px;color:{MUTED};',
    'em-url': 'word-break:break-all;',
}


def site_base_url() -> str:
    """URL publique du site, jamais une adresse locale dans un email."""
    url = str(getattr(settings, 'SITE_URL', '') or DEFAULT_SITE_URL).rstrip('/')
    if any(host in url for host in ('localhost', '127.0.0.1', '0.0.0.0')):  # nosec B104
        logger.warning('SITE_URL est locale (%r) : %s utilisé dans les emails', url, DEFAULT_SITE_URL)
        return DEFAULT_SITE_URL
    return url


def inline_styles(html: str) -> str:
    """Ajoute les styles de la charte à chaque balise ; un style déjà présent l'emporte."""
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup.find_all(True):
        if tag.has_attr('data-raw'):
            del tag['data-raw']
            continue
        style = STYLES.get(tag.name, '')
        for name in tag.get('class', []):
            style += CLASS_STYLES.get(name, '')
        if style:
            tag['style'] = style + tag.get('style', '')
    return str(soup)


# ── Contenu rédigé par l'équipe (éditeur, newsletters, modèles en base) ──────

_COLOR = re.compile(
    r'rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*(?:,\s*([\d.]+)\s*)?\)'
    r'|#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|\bwhite\b',
    re.IGNORECASE,
)


def _parse_color(value: str) -> Optional[tuple[int, int, int, float]]:
    match = _COLOR.search(value)
    if not match:
        return None
    if match.group(1):
        red, green, blue = (min(int(match.group(i)), 255) for i in (1, 2, 3))
        return red, green, blue, float(match.group(4) or 1)
    code = match.group(5)
    if not code:
        return 255, 255, 255, 1.0
    if len(code) == 3:
        code = ''.join(char * 2 for char in code)
    return int(code[0:2], 16), int(code[2:4], 16), int(code[4:6], 16), 1.0


def _luminance(red: float, green: float, blue: float) -> float:
    def channel(value: float) -> float:
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def _contrast_on_white(color: tuple[int, int, int, float]) -> float:
    red, green, blue, alpha = color
    mixed = (alpha * c + (1 - alpha) * 255 for c in (red, green, blue))
    return 1.05 / (_luminance(*mixed) + 0.05)


def _readable_color(color: tuple[int, int, int, float]) -> str:
    """Équivalent lisible sur fond blanc d'une couleur pensée pour fond noir."""
    red, green, blue, _ = color
    hue, _, saturation = colorsys.rgb_to_hls(red / 255, green / 255, blue / 255)
    if saturation < 0.45 or max(red, green, blue) - min(red, green, blue) < 40:
        return MUTED
    if 0.22 <= hue <= 0.47:
        return GREEN
    if 0.5 <= hue <= 0.75:
        return BLUE
    return '#9A3412'


def _declarations(style: str) -> list[tuple[str, str]]:
    pairs = (part.split(':', 1) for part in style.split(';') if ':' in part)
    return [(name.strip().lower(), value.strip()) for name, value in pairs]


def _on_dark_background(tag: Tag) -> bool:
    """Vrai si le texte est posé sur un fond opaque sombre (un bouton, par exemple)."""
    for element in [tag, *tag.parents]:
        if not isinstance(element, Tag):
            continue
        for name, value in reversed(_declarations(element.get('style') or '')):
            if name in ('background', 'background-color'):
                color = _parse_color(value)
                if color and color[3] >= 0.6:
                    return _contrast_on_white(color) >= 3
                break
    return False


def prepare_rich_html(html: str) -> str:
    """Adapte un contenu rédigé dans l'éditeur au fond clair des emails.

    L'éditeur et les modèles enregistrés utilisent les couleurs du site, sur
    fond noir : leur texte gris clair ou vert vif serait illisible sur blanc.
    Les liens et images relatifs, qui ne mènent nulle part depuis une boîte
    mail, deviennent absolus.
    """
    soup = BeautifulSoup(html or '', 'html.parser')
    base = site_base_url()
    for tag in soup.find_all(True):
        for attribute in ('href', 'src'):
            value = tag.get(attribute)
            if value and value.startswith('/'):
                tag[attribute] = f'https:{value}' if value.startswith('//') else base + value
        if tag.name == 'img' and not tag.has_attr('alt'):
            tag['alt'] = ''
        if not tag.get('style'):
            continue
        rewritten = []
        for name, value in _declarations(tag['style']):
            color = _parse_color(value)
            if color and name == 'color':
                if _contrast_on_white(color) < 4.5 and not _on_dark_background(tag):
                    value = _readable_color(color)
            elif color and name.startswith('border') and min(color[:3]) > 200:
                value = _COLOR.sub(LINE, value, count=1)
            elif color and name in ('background', 'background-color'):
                if min(color[:3]) > 200 and color[3] < 0.6:
                    value = PANEL
            rewritten.append(f'{name}:{value}')
        tag['style'] = ';'.join(rewritten) + ';'
    return str(soup)


def is_full_document(html: str) -> bool:
    return bool(re.search(r'<(?:!doctype|html|body)\b', html or '', re.IGNORECASE))


def render_composed_email(subject: str, body_html: str) -> str:
    """Habille un message rédigé par l'équipe avec la base commune.

    Un modèle enregistré comme page HTML complète est laissé tel quel :
    l'imbriquer dans une autre page le casserait.
    """
    if is_full_document(body_html):
        return body_html
    return render_to_string('emails/modele_email_premium.html', {
        'subject': subject,
        'body_content': body_html,
        'site_url': site_base_url(),
    })


# ── Version texte ────────────────────────────────────────────────────────────

_BLOCKS = {
    'address', 'article', 'blockquote', 'div', 'footer', 'h1', 'h2', 'h3', 'h4', 'header',
    'ol', 'p', 'pre', 'section', 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'ul',
}
_SKIPPED = {'head', 'script', 'style', 'template', 'title'}


def _link_text(tag: Tag) -> str:
    label = _children_text(tag).strip()
    href = (tag.get('href') or '').strip()
    if not href or href.startswith(('mailto:', 'tel:', '#')):
        return label
    bare = re.sub(r'^https?://', '', href).rstrip('/')
    if not label or label.rstrip('/') in (href.rstrip('/'), bare):
        return href
    return f'{label} : {href}'


def _children_text(tag: Tag) -> str:
    return ''.join(_node_text(child) for child in tag.children)


def _node_text(node) -> str:
    if isinstance(node, NavigableString):
        return '' if isinstance(node, Comment) else re.sub(r'[ \t\r\n]+', ' ', str(node))
    if not isinstance(node, Tag) or node.name in _SKIPPED or node.has_attr('data-text-skip'):
        return ''
    if node.name == 'br':
        return '\n'
    if node.name == 'hr':
        return '\n\n---\n\n'
    if node.name == 'img':
        return node.get('alt') or ''
    if node.name == 'a':
        return _link_text(node)
    if node.name == 'li':
        marker = '-'
        if node.parent is not None and node.parent.name == 'ol':
            marker = f"{len(node.find_previous_siblings('li')) + 1}."
        return f'\n{marker} {_children_text(node).strip()}\n'
    if node.name == 'tr' and node.find_parent('table', class_='em-rows') is not None:
        cells = [re.sub(r'\s*\n\s*', '\n', _children_text(cell).strip())
                 for cell in node.find_all(['td', 'th'], recursive=False)]
        return '\n' + ' : '.join(cell for cell in cells if cell) + '\n'
    if node.name in ('ol', 'ul') or (node.name == 'table' and 'em-rows' in node.get('class', [])):
        return '\n\n' + re.sub(r'\n\s*\n', '\n', _children_text(node)).strip() + '\n\n'
    if node.name in _BLOCKS:
        return f'\n\n{_children_text(node).strip(" ")}\n\n'
    return _children_text(node)


def html_to_text(html: str) -> str:
    """Version texte d'un email, tirée de son HTML pour rester toujours à jour."""
    text = _node_text(BeautifulSoup(html or '', 'html.parser').find('body')
                      or BeautifulSoup(f'<body>{html or ""}</body>', 'html.parser').body)
    text = re.sub(r'[\u200b\u200c\u200d\ufeff\u00ad]', '', text)
    lines = [re.sub(r' {2,}', ' ', line).strip() for line in text.split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip() + '\n'


def build_html_message(
    *,
    subject: str,
    html: str,
    to: list[str],
    from_email: Optional[str] = None,
    bcc: Optional[list[str]] = None,
    attachments: Optional[list[dict]] = None,
) -> EmailMultiAlternatives:
    """Message Django complet : version texte, version HTML et pièces jointes."""
    message = EmailMultiAlternatives(
        subject=subject, body=html_to_text(html), from_email=from_email, to=to, bcc=bcc,
    )
    message.attach_alternative(html, 'text/html')
    for attachment in attachments or []:
        message.attach(
            attachment.get('name', 'attachment'),
            attachment.get('content', b''),
            attachment.get('mime_type', 'application/octet-stream'),
        )
    return message
