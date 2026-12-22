"""Services related to leads, such as sending emails."""
from __future__ import annotations

import os
import logging

from django.conf import settings
from django.template.loader import render_to_string

from core.services.email_rendering import html_to_text, site_base_url

from .models import Lead

logger = logging.getLogger(__name__)


def _send_email(to_email: str, subject: str, message: str, html_body: str = None) -> bool:
    """
    Envoie un email via Brevo ou fallback Django.
    
    Args:
        to_email: Destinataire
        subject: Sujet de l'email
        message: Corps texte brut (fallback)
        html_body: Corps HTML optionnel (template premium TUS)
    """
    try:
        from core.services.email_backends import send_simple_email, brevo_service
        
        if html_body and brevo_service.is_configured():
            # Utiliser l'API Brevo avec HTML
            from core.services.email_backends import send_transactional_email
            
            result = send_transactional_email(
                to_email=to_email,
                subject=subject,
                html_content=html_body,
                tags=['lead', 'contact']
            )
            return result.get('success', False)
        
        # Fallback sur send_simple_email
        return send_simple_email(to_email=to_email, subject=subject, text_body=message, html_body=html_body)
    except ImportError:
        # Fallback si le module n'existe pas
        from django.core.mail import send_mail
        return send_mail(subject, message, None, [to_email]) > 0


class EmailService:
    """Service class responsible for sending emails on lead creation."""

    @staticmethod
    def send_confirmation_email(lead: Lead) -> bool:
        """Send a confirmation email to the prospect with a summary of their request."""
        subject = "Merci de votre demande – Trait d'Union Studio"
        html_body = render_to_string(
            'emails/notification_generic.html',
            {
                'headline': 'Votre demande est bien arrivée',
                'preheader': 'Nous revenons vers vous rapidement pour parler de votre projet.',
                'greeting': f"Bonjour {lead.name},",
                'intro': (
                    "Merci de nous avoir contactés. Notre équipe reviendra vers vous "
                    "dans les plus brefs délais."
                ),
                'rows': [
                    {'label': 'Type de projet', 'value': lead.get_project_type_display()},
                    {'label': 'Budget estimé', 'value': lead.get_budget_display() or 'Non spécifié'},
                    *([{'label': 'Téléphone', 'value': str(lead.phone)}] if lead.phone else []),
                    *([{'label': 'Site existant', 'value': lead.existing_url}] if lead.existing_url else []),
                ],
                'quote_label': 'Votre message',
                'quote': lead.message,
                'action_url': site_base_url(),
                'action_label': 'Visiter notre site',
                'reference': f"LEAD-{lead.pk}",
            },
        )
        message = html_to_text(html_body)

        return _send_email(lead.email, subject, message, html_body)

    @staticmethod
    def send_admin_notification(lead: Lead) -> bool:
        """Notify the site administrator of a new lead."""
        subject = f'Nouveau lead : {lead.name}'

        html_body = render_to_string(
            'emails/notification_generic.html',
            {
                'headline': 'Nouveau contact reçu',
                'preheader': lead.message,
                'intro': "Un prospect vient de vous contacter via le formulaire du site.",
                'rows': [
                    {'label': 'Nom', 'value': lead.name},
                    {'label': 'Email', 'value': lead.email},
                    {'label': 'Téléphone', 'value': str(lead.phone) if lead.phone else '—'},
                    {'label': 'Type de projet', 'value': lead.get_project_type_display()},
                    {'label': 'Budget', 'value': lead.get_budget_display() or 'Non spécifié'},
                    {'label': 'Site existant', 'value': lead.existing_url or '—'},
                    {'label': 'Pièce jointe', 'value': lead.attachment.name if lead.attachment else '—'},
                    {'label': 'IP', 'value': lead.ip_address or '—'},
                ],
                'quote_label': 'Message',
                'quote': lead.message,
                'action_url': f"{site_base_url()}/tus-gestion-secure/leads/lead/{lead.pk}/change/",
                'action_label': "Voir dans l'admin",
                'reference': f"LEAD-{lead.pk}",
            },
        )
        message = html_to_text(html_body)

        # Utiliser ADMIN_EMAIL ou TASK_NOTIFICATION_EMAIL
        admin_email = (
            os.environ.get('TASK_NOTIFICATION_EMAIL') or
            os.environ.get('ADMIN_EMAIL') or 
            getattr(settings, 'ADMIN_EMAIL', 'contact@traitdunion.studio')
        )
        
        return _send_email(admin_email, subject, message, html_body)
