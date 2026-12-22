"""Email service for payment confirmations."""
import logging

from django.template.loader import render_to_string
from django.conf import settings

from .email_rendering import build_html_message, site_base_url

logger = logging.getLogger(__name__)


def _resolve_client(invoice):
    """Résout le client d'une facture. Retourne (full_name, email) ou (None, None)."""
    client = invoice.client
    if not client and invoice.quote:
        client = invoice.quote.client
    if client:
        return client.full_name, client.email
    return None, None


def send_quote_deposit_confirmation_email(quote):
    """Send confirmation email after quote deposit payment."""
    try:
        context = {
            'quote': quote,
            'client_name': quote.client.full_name,
            'quote_number': quote.number,
            'site_url': site_base_url(),
        }
        
        html_content = render_to_string('emails/quote_deposit_confirmation.html', context)

        email = build_html_message(
            subject=f'Paiement reçu - Devis {quote.number}',
            html=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[quote.client.email],
        )
        email.send()
        
        return True
    except Exception as e:
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Erreur envoi email confirmation devis: {e}")
        return False


def send_invoice_payment_confirmation_email(invoice, is_partial=False):
    """Send confirmation email after invoice payment."""
    try:
        client_name, client_email = _resolve_client(invoice)
        if not client_email:
            logger.error(
                "Facture %s : impossible d'envoyer l'email de confirmation, "
                "aucun client résolu.",
                invoice.number,
            )
            return False

        remaining_balance = invoice.total_ttc - (invoice.amount_paid or 0)
        context = {
            'invoice': invoice,
            'is_partial': is_partial,
            'client_name': client_name,
            'invoice_number': invoice.number,
            'amount': invoice.amount_paid,
            'remaining_balance': remaining_balance,
            'site_url': site_base_url(),
        }
        
        html_content = render_to_string('emails/invoice_payment_confirmation.html', context)
        
        if is_partial:
            subject = f'Paiement partiel reçu - Facture {invoice.number}'
        else:
            subject = f'Paiement reçu - Facture {invoice.number}'

        email = build_html_message(
            subject=subject,
            html=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[client_email],
        )
        email.send()
        
        return True
    except Exception as e:
        logger.error("Erreur envoi email confirmation facture %s: %s", invoice.number, e)
        return False
