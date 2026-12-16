"""
Services applicatifs pour l'app ``devis``.

Ce module regroupe la logique métier de haut niveau qui ne doit pas
vivre directement dans les vues ou les modèles Django.

Principales responsabilités :
- Générer une facture à partir d'un devis accepté.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Union

from django.contrib.auth.models import User
from django.core.signing import Signer
from django.db import transaction
from django.db.models import Prefetch, prefetch_related_objects
from django.utils import timezone
from django.utils.crypto import constant_time_compare

from apps.audit.models import AuditLog
from apps.factures.models import Invoice, InvoiceItem
from .models import Quote, QuoteItem


@dataclass
class InvoiceCreationResult:
    """Résultat de la création d'une facture à partir d'un devis."""

    invoice: Invoice
    quote: Quote


class QuoteAlreadyInvoicedError(Exception):
    """Le devis a déjà été facturé."""


class QuoteStatusError(Exception):
    """Le devis n'est pas dans un état compatible avec la facturation."""


OFFLINE_STATUSES = {
    Quote.QuoteStatus.DRAFT,
    Quote.QuoteStatus.SENT,
    Quote.QuoteStatus.VALIDATED,
}


@dataclass(frozen=True)
class OfflineAgreement:
    """Accord du client attesté par un gestionnaire pour une version du devis."""

    actor: User
    revision: str
    reference: str = ""


def quote_revision(quote: Quote) -> str:
    """Lier la confirmation au client, au devis et aux lignes présentées."""
    items = sorted(
        (item.pk, item.service_id, item.description, item.quantity,
         item.unit_price, item.tax_rate, item.line_discount)
        for item in quote.quote_items.all()
    )
    snapshot = (
        quote.pk, quote.number, quote.client_id, quote.status, quote.issue_date,
        quote.valid_until, quote.message, quote.service_options, items,
    )
    payload = json.dumps(snapshot, default=str, sort_keys=True)
    return Signer(salt="devis.offline_agreement").signature(payload)


def _check_conversion(q: Quote, agreement: OfflineAgreement | None) -> None:
    if q.status == Quote.QuoteStatus.INVOICED or q.invoices.exists():
        raise QuoteAlreadyInvoicedError(f"{q.number} a déjà été facturé. Consultez les factures existantes.")

    if agreement is not None:
        if q.status not in OFFLINE_STATUSES or not constant_time_compare(
            agreement.revision, quote_revision(q)
        ):
            raise QuoteStatusError(f"{q.number} a changé. Vérifiez le devis avant de confirmer l’accord.")
        return

    if q.status == Quote.QuoteStatus.ACCEPTED:
        return
    if q.status in OFFLINE_STATUSES:
        raise QuoteStatusError(
            f"{q.number} ({q.get_status_display()}) — l’accord du client est requis. "
            "Si vous l’avez déjà obtenu, utilisez « Facturer avec accord hors plateforme »."
        )
    raise QuoteStatusError(f"{q.number} ({q.get_status_display()}) ne peut pas être facturé.")


@transaction.atomic
def create_invoice_from_quote(
    quote: Union[int, Quote], *, agreement: OfflineAgreement | None = None,
) -> InvoiceCreationResult:
    """
    Crée une facture à partir d'un devis accepté.

    Paramètres
    ----------
    quote :
        Instance de :class:`Quote` ou identifiant primaire du devis.

    Règles métier
    -------------
    - Le devis doit être accepté en ligne ou avoir un accord hors plateforme explicite.
    - Si une facture existe déjà pour ce devis, une erreur est levée.
    - Les lignes (:class:`QuoteItem`) sont copiées vers
      :class:`factures.models.InvoiceItem` avec leurs valeurs figées.
    - Les totaux HT / TVA / TTC sont recopiés depuis le devis après
      recalcul éventuel.
    - Le statut du devis est passé à ``INVOICED``.
    """
    # Deux clics peuvent avoir chargé le même devis accepté avant le premier commit.
    pk = quote if isinstance(quote, int) else quote.pk
    q = Quote.objects.select_for_update().get(pk=pk)
    # Une ligne ne doit pas changer entre la vérification de l'accord et la copie.
    prefetch_related_objects(
        [q], Prefetch("quote_items", queryset=QuoteItem.objects.select_for_update().order_by("pk")),
    )
    _check_conversion(q, agreement)
    q.compute_totals()
    q.refresh_from_db(fields=["total_ht", "tva", "total_ttc"])

    # Créer la facture avec FK client direct
    invoice = Invoice.objects.create(
        quote=q,
        client_id=q.client_id,
        issue_date=date.today(),
        total_ht=q.total_ht,
        tva=q.tva,
        total_ttc=q.total_ttc,
        discount=Decimal("0.00"),
        amount=q.total_ttc,
        notes=q.message or "",
    )

    # Copier les lignes
    for item in q.quote_items.all():
        description = item.description or (
            item.service.title if item.service else ""
        )
        InvoiceItem.objects.create(
            invoice=invoice,
            description=description,
            quantity=item.quantity,
            unit_price=item.unit_price,
            tax_rate=item.tax_rate,
            line_discount=item.line_discount,
        )

    if agreement is not None:
        # Conserver la validation administrative et les preuves de signature en ligne.
        # Le journal et la facture sont enregistrés dans la même transaction.
        AuditLog.log_action(
            action_type=AuditLog.ActionType.QUOTE_ACCEPTED,
            actor=agreement.actor,
            content_type="devis.Quote",
            object_id=q.pk,
            description=f"Accord hors plateforme pour {q.number} enregistré lors de la création de {invoice.number}.",
            metadata={
                "method": "offline", "reference": agreement.reference,
                "previous_status": q.status, "invoice_id": invoice.pk,
                "client_id": q.client_id, "total_ttc": str(q.total_ttc),
            },
        )

    now = timezone.now()
    q.validations.filter(confirmed_at__isnull=True, expires_at__gt=now).update(expires_at=now)
    q.status = Quote.QuoteStatus.INVOICED
    q.save(update_fields=["status"])

    if isinstance(quote, Quote):
        # Les appelants historiques continuent à utiliser l’instance d’origine.
        quote.status = q.status
        quote.total_ht, quote.tva, quote.total_ttc = q.total_ht, q.tva, q.total_ttc

    return InvoiceCreationResult(invoice=invoice, quote=q)
