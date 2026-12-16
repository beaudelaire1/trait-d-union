"""Retour utilisateur commun aux actions de facturation du personnel."""

import logging

from django.contrib import messages
from django.core.exceptions import PermissionDenied

from .services import QuoteAlreadyInvoicedError, QuoteStatusError, create_invoice_from_quote

logger = logging.getLogger(__name__)


def can_invoice(user):
    return user.has_perms(("devis.change_quote", "factures.add_invoice"))


def invoice_for_staff(request, quote, *, agreement=None):
    """Isoler chaque conversion et ne signaler un succès qu'après sa transaction."""
    if not can_invoice(request.user):
        raise PermissionDenied
    try:
        result = create_invoice_from_quote(quote, agreement=agreement)
    except (QuoteStatusError, QuoteAlreadyInvoicedError) as exc:
        messages.warning(request, str(exc))
        return None
    except Exception:
        # Le lot doit continuer même si une ligne provoque une erreur en base.
        logger.exception("Échec de la conversion du devis %s", quote.pk)
        messages.error(request, f"Échec de la conversion de {quote.number}. Consultez le journal du serveur.")
        return None

    messages.success(request, f"{result.quote.number} — facture {result.invoice.number} créée en brouillon.")
    return result
