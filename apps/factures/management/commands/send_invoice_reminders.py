"""Relances automatiques des factures impayées (dunning).

Planifiée chaque matin par ``ensure_schedules`` (Django-Q).

Règles :
- facture envoyée, partiellement payée ou en retard, échue, avec un solde ;
- jamais pour les brouillons, avoirs, démos ou refacturations ;
- une relance à la fois : niveau N+1 seulement si l'échéance est dépassée
  d'au moins ``THRESHOLDS[N+1]`` jours ET si la relance précédente date d'au
  moins ``MIN_GAP_DAYS`` jours — une vieille facture ne reçoit donc jamais
  plusieurs relances d'un coup, ni un « dernier rappel » d'emblée ;
- les factures échues depuis plus de ``MAX_OVERDUE_DAYS`` jours sans aucune
  relance sont laissées au suivi manuel (données anciennes, peut-être réglées
  hors plateforme) ;
- cocher « Processus de relance terminé » dans l'admin arrête les relances.

``--dry-run`` liste les relances sans rien envoyer.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db.models import F
from django.utils import timezone

from apps.factures.models import Invoice

# Jours de retard minimum pour chaque niveau de relance.
THRESHOLDS = {1: 3, 2: 10, 3: 20, 4: 35}
MIN_GAP_DAYS = 7
MAX_OVERDUE_DAYS = 90
MAX_LEVEL = 4


def next_reminder_level(invoice: Invoice, today) -> int | None:
    """Niveau de la relance à envoyer aujourd'hui, ou ``None``."""
    if invoice.dunning_completed or invoice.is_credit_note or not invoice.due_date:
        return None
    if invoice.remaining_due <= Decimal('0'):
        return None
    days_late = (today - invoice.due_date).days
    level = (invoice.last_reminder_level or 0) + 1
    if level > MAX_LEVEL or days_late < THRESHOLDS[level]:
        return None
    if level == 1 and days_late > MAX_OVERDUE_DAYS:
        return None
    last = invoice.last_reminder_date
    if last and (today - last).days < MIN_GAP_DAYS:
        return None
    return level


class Command(BaseCommand):
    help = "Envoie les relances des factures échues et impayées."

    def add_arguments(self, parser) -> None:
        parser.add_argument('--dry-run', action='store_true', help="Liste sans envoyer.")

    def handle(self, *args, dry_run: bool = False, **options) -> None:
        if not getattr(settings, 'INVOICE_DUNNING_ENABLED', True):
            self.stdout.write("Relances désactivées (INVOICE_DUNNING_ENABLED=False).")
            return

        from apps.factures.services import PremiumEmailService

        today = timezone.localdate()
        candidates = (
            Invoice.objects
            .filter(
                status__in=[
                    Invoice.InvoiceStatus.SENT,
                    Invoice.InvoiceStatus.PARTIAL,
                    Invoice.InvoiceStatus.OVERDUE,
                ],
                due_date__lt=today,
                dunning_completed=False,
                is_credit_note=False,
                client__isnull=False,
            )
            .exclude(client__email='')
            .select_related('client')
        )

        email_service = None if dry_run else PremiumEmailService()
        sent = skipped = failed = 0
        for invoice in candidates:
            level = next_reminder_level(invoice, today)
            if level is None:
                skipped += 1
                continue
            label = f"{invoice.number} → relance {level} ({invoice.client.email}, reste {invoice.remaining_due} €)"
            if dry_run:
                self.stdout.write(f"[dry-run] {label}")
                sent += 1
                continue
            try:
                ok = email_service.send_invoice_notification(invoice, reminder_level=level)
            except Exception as exc:  # une facture en échec ne bloque pas les autres
                self.stderr.write(f"Échec {label} : {exc}")
                ok = False
            if not ok:
                failed += 1
                continue
            updates = {
                'last_reminder_level': level,
                'last_reminder_date': today,
                'reminder_count': F('reminder_count') + 1,
                'dunning_completed': level >= MAX_LEVEL,
            }
            if invoice.status == Invoice.InvoiceStatus.SENT:
                updates['status'] = Invoice.InvoiceStatus.OVERDUE
            Invoice.objects.filter(pk=invoice.pk).update(**updates)
            sent += 1
            self.stdout.write(f"Envoyée : {label}")

        self.stdout.write(f"Relances : {sent} envoyée(s), {failed} échec(s), {skipped} sans action.")
