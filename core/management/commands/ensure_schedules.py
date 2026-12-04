"""Crée (ou met à jour) les tâches planifiées Django-Q de la plateforme.

Lancée à chaque démarrage du conteneur par ``deploy/run_coolify.py`` : les
tâches récurrentes ne dépendent plus d'une configuration manuelle dans Coolify.
Idempotente — chaque tâche est identifiée par son nom.

Si des « Scheduled Tasks » équivalentes ont été créées à la main dans Coolify,
supprimez-les pour éviter les doubles exécutions.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone


def _next_at(hour: int, minute: int = 0, weekday: int | None = None) -> datetime:
    """Prochaine occurrence locale de hh:mm (et du jour de semaine donné)."""
    now = timezone.localtime()
    candidate = timezone.make_aware(datetime.combine(now.date(), time(hour, minute)))
    while candidate <= now or (weekday is not None and candidate.weekday() != weekday):
        candidate += timedelta(days=1)
    return candidate


def schedule_specs():
    from django_q.models import Schedule
    return [
        {
            'name': 'resend_unsent_simulator_reports',
            'schedule_type': Schedule.MINUTES, 'minutes': 15,
            'next_run': lambda: timezone.now() + timedelta(minutes=5),
        },
        {
            'name': 'sync_google_reviews',
            'schedule_type': Schedule.MINUTES, 'minutes': 360,
            'next_run': lambda: timezone.now() + timedelta(minutes=10),
        },
        {
            'name': 'audit_portfolio_projects',
            'schedule_type': Schedule.WEEKLY, 'minutes': None,
            'next_run': lambda: _next_at(4, 0, weekday=0),  # lundi 04:00
        },
        {
            'name': 'send_invoice_reminders',
            'schedule_type': Schedule.DAILY, 'minutes': None,
            'next_run': lambda: _next_at(9, 0),  # chaque jour 09:00
        },
    ]


class Command(BaseCommand):
    help = "Crée ou met à jour les tâches planifiées Django-Q."

    def handle(self, *args, **options) -> None:
        from django_q.models import Schedule

        for spec in schedule_specs():
            defaults = {
                'func': 'django.core.management.call_command',
                'args': repr(spec['name']),
                'schedule_type': spec['schedule_type'],
                'minutes': spec['minutes'],
                'repeats': -1,
            }
            obj, created = Schedule.objects.get_or_create(
                name=spec['name'],
                defaults={**defaults, 'next_run': spec['next_run']()},
            )
            if not created:
                changed = [k for k, v in defaults.items() if getattr(obj, k) != v]
                if changed:
                    for k in changed:
                        setattr(obj, k, defaults[k])
                    obj.next_run = spec['next_run']()
                    obj.save()
            state = 'créée' if created else ('mise à jour' if not created and changed else 'ok')
            self.stdout.write(f"Planification {spec['name']} : {state}")
