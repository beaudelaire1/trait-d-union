"""Relance automatique des leads sans réponse.

Usage :
    python manage.py followup_leads          # dry-run (affiche sans envoyer)
    python manage.py followup_leads --send   # envoie les relances

Logique :
- Lead NEW créé il y a 48-72h → relance J+2
- Lead CONTACTED sans activité depuis 7j → relance J+7
- Maximum 1 relance par lead (tracé dans notes)
- Priorise les leads à score élevé

Planification recommandée : cron quotidien à 9h ou django-q2 schedule.
"""
import logging
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.template.loader import render_to_string
from django.utils import timezone

from apps.leads.models import Lead, LeadStatus
from core.services.email_rendering import site_base_url

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Relance automatique des leads NEW (J+2) et CONTACTED (J+7)"

    def add_arguments(self, parser):
        parser.add_argument(
            '--send', action='store_true',
            help='Envoyer les emails (sinon dry-run)',
        )

    def handle(self, *args, **options):
        send = options['send']
        now = timezone.now()

        # J+2 : leads NEW créés il y a 48-72h
        new_leads = Lead.objects.filter(
            status=LeadStatus.NEW,
            created_at__lte=now - timedelta(hours=48),
            created_at__gte=now - timedelta(hours=72),
        ).exclude(
            notes__icontains='[RELANCE-AUTO]',
        ).order_by('-score')

        # J+7 : leads CONTACTED sans activité depuis 7j
        contacted_leads = Lead.objects.filter(
            status=LeadStatus.CONTACTED,
            created_at__lte=now - timedelta(days=7),
            created_at__gte=now - timedelta(days=10),
        ).exclude(
            notes__icontains='[RELANCE-AUTO-J7]',
        ).order_by('-score')

        self.stdout.write(f"Leads NEW à relancer (J+2) : {new_leads.count()}")
        self.stdout.write(f"Leads CONTACTED à relancer (J+7) : {contacted_leads.count()}")

        count = 0

        for lead in new_leads:
            if send:
                self._send_followup_j2(lead)
                lead.notes = (lead.notes or '') + f"\n[RELANCE-AUTO] {now.strftime('%d/%m/%Y %H:%M')}"
                lead.status = LeadStatus.CONTACTED
                lead.save(update_fields=['notes', 'status'])
            self.stdout.write(f"  → {lead.name} ({lead.email}) score={lead.score}")
            count += 1

        for lead in contacted_leads:
            if send:
                self._send_followup_j7(lead)
                lead.notes = (lead.notes or '') + f"\n[RELANCE-AUTO-J7] {now.strftime('%d/%m/%Y %H:%M')}"
                lead.save(update_fields=['notes'])
            self.stdout.write(f"  → J+7 {lead.name} ({lead.email}) score={lead.score}")
            count += 1

        mode = "ENVOYÉ" if send else "DRY-RUN"
        self.stdout.write(self.style.SUCCESS(f"[{mode}] {count} relance(s) traitée(s)."))

    def _send_followup_j2(self, lead):
        """Email de relance J+2 pour un lead NEW."""
        from core.tasks import async_send_generic_email

        first_name = lead.name.split()[0] if lead.name.strip() else ''

        subject = "Avez-vous des questions sur votre projet ?"
        if first_name:
            subject = f"{first_name}, avez-vous des questions sur votre projet ?"
        html = render_to_string('emails/lead_followup_j2.html', {
            'first_name': first_name,
            'contact_url': f"{site_base_url()}/contact/",
        })

        async_send_generic_email(lead.email, subject, html)

    def _send_followup_j7(self, lead):
        """Email de relance J+7 pour un lead CONTACTED."""
        from core.tasks import async_send_generic_email

        first_name = lead.name.split()[0] if lead.name.strip() else ''
        site_url = site_base_url()

        subject = "Votre projet est-il toujours d'actualité ?"
        if first_name:
            subject = f"{first_name}, votre projet est-il toujours d'actualité ?"
        html = render_to_string('emails/lead_followup_j7.html', {
            'first_name': first_name,
            'contact_url': f"{site_url}/contact/",
            'simulators_url': f"{site_url}/simulateur/",
            'articles_url': f"{site_url}/chroniques/",
        })

        async_send_generic_email(lead.email, subject, html)
