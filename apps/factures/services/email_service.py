"""Service d'envoi d'emails pour les factures."""
from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)


class PremiumEmailService:
    """Envoi d'email avec PDF de facture en pièce jointe.

    Cette implémentation utilise Brevo si configuré, sinon fallback Django.
    Utilise le template premium TUS emails/modele_invoice.html.
    """

    def __init__(self, from_email: Optional[str] = None) -> None:
        self.from_email = from_email or getattr(settings, "DEFAULT_FROM_EMAIL", None)
        self.from_name = getattr(settings, "DEFAULT_FROM_NAME", "Trait d'Union Studio")

    REMINDER_TEXTS = {
        1: "Sauf erreur de notre part, le règlement de cette facture ne nous est pas encore parvenu. "
           "Si le paiement est en cours, merci de ne pas tenir compte de ce message.",
        2: "Nous revenons vers vous au sujet de cette facture, dont l'échéance est dépassée. "
           "Merci de procéder à son règlement dans les meilleurs délais.",
        3: "Malgré nos précédents rappels, cette facture reste impayée. "
           "Merci de régulariser la situation sous 8 jours ou de nous contacter.",
        4: "Dernier rappel avant mise en demeure : cette facture reste impayée malgré nos relances. "
           "Sans règlement ou retour de votre part sous 8 jours, nous serons contraints d'engager les suites prévues.",
    }

    def send_invoice_notification(
        self, invoice, payment_url: Optional[str] = None, *, reminder_level: int = 0,
    ) -> bool:
        """Envoie la facture au client (et en copie à l'admin).

        Utilise le template premium TUS avec charte graphique.
        
        - Sujet: « Facture {number} »
        - Corps: template emails/modele_invoice.html
        - PJ: le PDF de la facture (généré au préalable)
        """
        # Récupérer les infos client
        client = None
        client_name = ""
        client_email = None
        
        # Client de la facture d'abord ; le devis n'est qu'un repli. Sans ce
        # repli inversé, une facture créée sans devis partait chez l'admin.
        client = getattr(invoice, 'client', None)
        if client is None and getattr(invoice, 'quote', None):
            client = getattr(invoice.quote, 'client', None)
        if client:
            client_name = getattr(client, 'full_name', '') or getattr(client, 'nom', '')
            client_email = getattr(client, 'email', None)
        if not client_email:
            logger.warning(
                "Facture %s : aucun email client — envoi à l'admin uniquement.",
                invoice.number,
            )

        admin_email = getattr(settings, "ADMIN_EMAIL", None) or "contact@traitdunion.studio"
        
        # Destinataire principal (client si disponible, sinon admin)
        recipient = client_email if client_email else admin_email
        
        branding = getattr(settings, 'INVOICE_BRANDING', {})
        company_name = branding.get('name', "Trait d'Union Studio")
        
        subject = f"Facture {invoice.number} – {company_name}"
        reminder_text = self.REMINDER_TEXTS.get(reminder_level, "") if reminder_level else ""
        if reminder_text:
            if not client_email:
                # Une relance n'a de sens que chez le client.
                return False
            prefix = "Dernier rappel" if reminder_level >= 4 else "Rappel"
            subject = (
                f"{prefix} : facture {invoice.number} – reste à payer "
                f"{invoice.remaining_due} € – {company_name}"
            )
        
        # Construire l'URL de vue en ligne
        site_url = str(getattr(settings, 'SITE_URL', 'https://traitdunion.studio')).rstrip('/')
        # Sécurité : ne jamais envoyer un lien localhost par email
        if any(h in site_url for h in ('localhost', '127.0.0.1', '0.0.0.0')):
            site_url = 'https://traitdunion.studio'
        view_url = None
        if hasattr(invoice, 'public_token') and invoice.public_token:
            try:
                view_url = f"{site_url}{reverse('factures:public_pdf', kwargs={'token': invoice.public_token})}"
            except Exception:
                pass
            # Lien de paiement en ligne tant qu'il reste un solde.
            remaining = getattr(invoice, 'remaining_due', None)
            if payment_url is None and remaining and remaining > 0:
                try:
                    payment_url = f"{site_url}{reverse('factures:pay', kwargs={'token': invoice.public_token})}"
                except Exception:
                    pass

        # Générer le HTML via le template premium TUS
        html_body = render_to_string(
            'emails/modele_invoice.html',
            {
                'invoice': invoice,
                'client_name': client_name or 'Bonjour',
                'company_name': company_name,
                'payment_url': payment_url,
                'view_url': view_url,
                'reminder_text': reminder_text,
            },
        )
        
        # Corps texte fallback
        paid_line = ""
        if (invoice.amount_paid or 0) > 0:
            paid_line = (
                f"Déjà réglé : {invoice.amount_paid} €. "
                f"Reste à payer : {invoice.remaining_due} €.\n"
            )
        text_body = (
            f"Bonjour{' ' + client_name if client_name else ''},\n\n"
            f"{reminder_text or f'Veuillez trouver ci-jointe votre facture {invoice.number}.'}\n"
            f"Montant TTC: {invoice.total_ttc} €.\n"
            f"{paid_line}"
            f"{'Payer en ligne : ' + payment_url + chr(10) if payment_url else ''}\n"
            f"Merci pour votre confiance,\n"
            f"{company_name}"
        )

        # Générer le PDF
        pdf_bytes = None
        pdf_filename = f"facture_{invoice.number}.pdf"
        
        if getattr(invoice, "pdf", None) and invoice.pdf:
            try:
                pdf_bytes = invoice.pdf.read()
                pdf_filename = invoice.pdf.name.split("/")[-1]
            except Exception:
                pass
        
        if not pdf_bytes:
            try:
                pdf_bytes = invoice.generate_pdf(attach=False)
            except Exception as e:
                logger.error(f"Erreur génération PDF facture {invoice.number}: {e}")

        # Préparer les pièces jointes
        attachments = []
        if pdf_bytes:
            attachments.append({
                'name': pdf_filename,
                'content': pdf_bytes,
                'mime_type': 'application/pdf'
            })

        # Envoyer via Brevo ou fallback Django
        try:
            from core.services.email_backends import send_simple_email, brevo_service
            
            if brevo_service.is_configured():
                # Utiliser l'API Brevo avec HTML
                from core.services.email_backends import send_transactional_email
                
                result = send_transactional_email(
                    to_email=recipient,
                    subject=subject,
                    html_content=html_body,
                    from_email=self.from_email,
                    from_name=self.from_name,
                    attachments=attachments if attachments else None,
                    tags=['facture', 'invoice', f'invoice-{invoice.number}']
                )
                
                # Envoyer copie à l'admin si client est le destinataire principal
                if client_email and admin_email and client_email != admin_email:
                    send_transactional_email(
                        to_email=admin_email,
                        subject=f"[Copie] {subject}",
                        html_content=html_body,
                        from_email=self.from_email,
                        from_name=self.from_name,
                        attachments=attachments if attachments else None,
                        tags=['facture', 'invoice', 'admin-copy']
                    )
                
                success = result.get('success', False)
                if success:
                    logger.info(f"Facture {invoice.number} envoyée via Brevo à {recipient} (template premium TUS)")
                return success
            else:
                # Fallback Django
                return send_simple_email(
                    to_email=recipient,
                    subject=subject,
                    text_body=text_body,
                    html_body=html_body,
                    from_email=self.from_email,
                    attachments=attachments if attachments else None,
                    bcc=[admin_email] if client_email and admin_email else None
                )
                
        except ImportError:
            # Ultime fallback avec Django EmailMessage
            from django.core.mail import EmailMessage
            
            message = EmailMessage(
                subject=subject,
                body=text_body,
                from_email=self.from_email,
                to=[recipient],
                bcc=[admin_email] if admin_email and recipient != admin_email else None,
            )
            
            if attachments:
                for att in attachments:
                    message.attach(att['name'], att['content'], att.get('mime_type', 'application/pdf'))
            
            return bool(message.send(fail_silently=True))
