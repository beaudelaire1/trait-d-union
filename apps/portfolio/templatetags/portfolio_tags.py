"""Template filters for the portfolio app."""
from __future__ import annotations

import html as html_module
import re

import nh3
from django import template
from django.utils.html import linebreaks
from django.utils.safestring import mark_safe

register = template.Library()

_NBSP_ENTITY_RE = re.compile(r"&(?:nbsp|#0*160|#x0*a0);", re.IGNORECASE)


def _normalize_breakable_spaces(value: str) -> str:
    """Turn editor-inserted non-breaking spaces into regular spaces.

    TinyMCE can persist pasted paragraphs with ``&nbsp;`` between every word.
    Once rendered inside the portfolio's clipped layout, the whole paragraph
    becomes effectively unbreakable and disappears beyond the viewport.
    Named, decimal, hexadecimal and literal NBSP variants are all handled
    without decoding unrelated entities before sanitization.
    """
    return _NBSP_ENTITY_RE.sub(" ", value).replace("\u00a0", " ")


# Tags HTML autorisés en sortie (whitelist stricte)
ALLOWED_TAGS = {
    "p", "br",
    "strong", "b", "em", "i", "u",
    "ul", "ol", "li",
    "h3", "h4", "h5",
    "blockquote",
    "a",
    "code", "hr",
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title", "target"},
}

# Une balise de bloc suffit à prouver que le texte est structuré. Sans aucune
# d'elles, les paragraphes ne sont que des lignes vides — invisibles en HTML.
_BLOC_RE = re.compile(
    r"<\s*(?:p|div|ul|ol|li|h[1-6]|blockquote|pre|table|br|hr)\b",
    re.IGNORECASE,
)

@register.filter(name="safe_html")
def safe_html_filter(value: str) -> str:
    """Sanitize HTML from TinyMCE — keep only whitelisted tags.

    Usage: {{ project.objective|safe_html }}
    """
    if not value:
        return ""
    value = _normalize_breakable_spaces(value)
    # Une fiche saisie au kilomètre dans l'admin arrive sans balise de bloc :
    # ses paragraphes n'y sont que des lignes vides, et le HTML les avale. Le
    # texte s'affiche alors d'un seul tenant, sans le moindre retour à la
    # ligne. On rétablit les paragraphes avant l'assainissement — nh3 passe
    # ensuite et reste seul juge de ce qui sort.
    if not _BLOC_RE.search(value):
        value = linebreaks(value)
    clean = nh3.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
    )
    # The value is trusted only after nh3 has applied the explicit allow-list.
    return mark_safe(clean)  # nosec B308, B703


@register.filter(name="plain_text")
def plain_text_filter(value: str) -> str:
    """Strip ALL HTML tags and decode entities → plain unicode text.

    Usage: {{ project.objective|plain_text|truncatewords:20 }}
    Idéal pour les meta descriptions, alt text, et aperçus de cards.
    """
    if not value:
        return ""
    # 1. Strip all tags (nh3 with empty tag set)
    stripped = nh3.clean(_normalize_breakable_spaces(value), tags=set())
    # 2. Decode HTML entities (&eacute; → é, &amp; → &, etc.)
    return html_module.unescape(stripped).replace("\u00a0", " ")


# Keep backward-compat alias for any template still using |md
@register.filter(name="md")
def markdown_filter(value: str) -> str:
    """Backward-compatible alias — just sanitizes HTML now."""
    return safe_html_filter(value)


# ── Audit Ch.05 — score 0-100 → grade lettre (A+/A/A-/B+/B/C/D/F) ────
@register.filter(name="score_grade")
def score_grade(value) -> str:
    """Convertit un score 0-100 en grade lettre type SSL Labs.

    Usage : {{ score|score_grade }}  →  "A+", "A", "B+", "C", ...
    Échelle alignée sur les conventions courantes (PageSpeed ≥90 = A+).
    """
    try:
        s = int(value)
    except (TypeError, ValueError):
        return ""
    if s >= 95:
        return "A+"
    if s >= 90:
        return "A"
    if s >= 85:
        return "A-"
    if s >= 80:
        return "B+"
    if s >= 70:
        return "B"
    if s >= 60:
        return "C"
    if s >= 50:
        return "D"
    return "F"


@register.filter(name="grade_label")
def grade_label(grade: str) -> str:
    """Renvoie un libellé qualitatif à partir d'un grade lettre."""
    if not grade:
        return ""
    g = grade.upper().strip()
    return {
        "A+": "Excellent",
        "A": "Très bon",
        "A-": "Très bon",
        "B+": "Bon",
        "B": "Bon",
        "C": "Moyen",
        "D": "À améliorer",
        "F": "Critique",
    }.get(g, "")
