"""Services for the Simulateur app.

Génère le rapport PDF d'un simulateur et l'envoie par email au lead.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from core.services.document_generator import DocumentGenerator

from .models import SimulatorReport
from .report_content import interpret
from .report_content_overrides import get_content_for

logger = logging.getLogger(__name__)


class SimulatorReportService:
    """Génération + envoi du rapport PDF d'un simulateur."""

    @classmethod
    def generate_pdf(
        cls,
        report: SimulatorReport,
        *,
        charts: list | None = None,
    ) -> bytes:
        """Rend le template PDF générique et produit les bytes."""
        branding = DocumentGenerator.get_branding()
        snapshot = report.snapshot or {}
        results = snapshot.get('results') or []
        user_inputs = snapshot.get('user_inputs') or []

        # Interprétation conditionnelle : bullets concrets basés sur les
        # VRAIES valeurs saisies / calculées par l'utilisateur.
        interpretation = interpret(
            report.tool_slug,
            user_inputs=user_inputs,
            results=results,
        )

        context = {
            'report': report,
            'branding': branding,
            'tool_name': report.tool_name,
            'tool_slug': report.tool_slug,
            'snapshot': snapshot,
            # Champs pratiques si fournis par le front.
            'verdict': snapshot.get('verdict') or interpretation.get('verdict'),
            'score': snapshot.get('score'),
            'sections': snapshot.get('sections', []),
            'tables': snapshot.get('tables', []),
            'details': snapshot.get('details', []),
            'recommendations': (
                snapshot.get('recommendations')
                or interpretation.get('recommendations', [])
            ),
            'user_inputs': user_inputs,
            'results': results,
            'charts': charts or [],
            'headline': interpretation.get('headline'),
            'analysis': interpretation.get('analysis', []),
            'strategic': get_content_for(report.tool_slug),
            'generated_at': timezone.now(),
        }

        html = render_to_string('pdf/simulateur_report.html', context)
        return DocumentGenerator._render_pdf(html)

    @classmethod
    def deliver(
        cls,
        report: SimulatorReport,
        *,
        pdf_bytes: bytes | None = None,
        charts: list | None = None,
    ) -> bool:
        """Envoie le rapport ET enregistre l'état d'envoi de façon durable.

        - succès : ``pdf_sent_at`` est horodaté, ``send_error`` vidé ;
        - échec  : ``send_error`` stocké, ``send_attempts`` incrémenté.

        Le flag persisté permet à la commande ``resend_unsent_simulator_reports``
        (cron) de renvoyer les rapports non partis — garantissant la livraison
        même si le thread d'envoi est tué (recyclage worker / déploiement).
        Retourne ``True`` si l'email est parti.
        """
        from django.db.models import F

        try:
            cls.send(report, pdf_bytes=pdf_bytes, charts=charts)
        except Exception as exc:
            logger.exception(
                "Échec envoi rapport simulateur #%s",
                report.pk,
            )
            SimulatorReport.objects.filter(pk=report.pk).update(
                send_attempts=F('send_attempts') + 1,
                send_error=str(exc)[:2000],
            )
            return False

        SimulatorReport.objects.filter(pk=report.pk).update(
            pdf_sent_at=timezone.now(),
            send_attempts=F('send_attempts') + 1,
            send_error='',
        )
        return True

    @classmethod
    def send(
        cls,
        report: SimulatorReport,
        *,
        pdf_bytes: bytes | None = None,
        charts: list | None = None,
    ) -> None:
        """Génère et envoie le rapport par email au lead.

        Accepte des ``pdf_bytes`` déjà générés pour éviter un double rendu
        lorsqu'un téléchargement direct a été effectué.
        """
        from core.services.email_rendering import build_html_message, site_base_url

        if pdf_bytes is None:
            pdf_bytes = cls.generate_pdf(report, charts=charts)

        context = {
            'report': report,
            'tool_name': report.tool_name,
            'site_url': site_base_url(),
        }
        html_body = render_to_string('emails/simulateur_report.html', context)

        subject = f"Votre rapport : {report.tool_name}"
        from_email = getattr(
            settings, 'DEFAULT_FROM_EMAIL', 'contact@traitdunion.studio'
        )

        msg = build_html_message(
            subject=subject,
            html=html_body,
            from_email=from_email,
            to=[report.email],
            attachments=[{
                'name': f"rapport_{report.tool_slug}.pdf",
                'content': pdf_bytes,
                'mime_type': 'application/pdf',
            }],
        )

        try:
            msg.send(fail_silently=False)
        except Exception as exc:
            logger.exception(
                "Échec envoi rapport simulateur %s à %s",
                report.tool_slug,
                report.email,
            )
            report.send_error = str(exc)[:500]
            report.save(update_fields=['send_error'])
            raise

        report.pdf_sent_at = timezone.now()
        report.save(update_fields=['pdf_sent_at'])

        # Notification interne (best-effort).
        try:
            admin_email = getattr(settings, 'ADMIN_EMAIL', None)
            if admin_email:
                admin_html = render_to_string('emails/notification_generic.html', {
                    'headline': 'Nouveau rapport demandé',
                    'message': f"Un visiteur a demandé le rapport « {report.tool_name} ».",
                    'details': [
                        {'label': 'Email', 'value': report.email},
                        {'label': 'Nom', 'value': report.name or '—'},
                        {'label': 'Entreprise', 'value': report.company or '—'},
                        {'label': 'Outil', 'value': report.tool_name},
                        {'label': 'IP', 'value': report.ip_address or '—'},
                    ],
                })
                build_html_message(
                    subject=f"[Lead simulateur] {report.tool_name} – {report.email}",
                    html=admin_html,
                    from_email=from_email,
                    to=[admin_email],
                ).send(fail_silently=True)
        except Exception:
            logger.exception("Échec notification admin lead simulateur")