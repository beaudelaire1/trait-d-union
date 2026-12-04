"""Paiements de factures : partiel, solde, Stripe, renvoi au client, portail."""
from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.urls import reverse

from apps.clients.models import ClientProfile
from apps.factures.models import Invoice
from core.services.stripe_service import StripePaymentService
from core.utils import validate_file_magic


@pytest.fixture
def client_profile(db):
    return ClientProfile.objects.create(
        full_name='Jeanne Client', email='jeanne@client.test', phone='+594600000001',
    )


@pytest.fixture
def invoice(client_profile):
    inv = Invoice.objects.create(client=client_profile, status=Invoice.InvoiceStatus.SENT)
    Invoice.objects.filter(pk=inv.pk).update(total_ttc=Decimal('1000.00'))
    inv.refresh_from_db()
    return inv


@pytest.fixture
def admin_user(db):
    return User.objects.create_superuser('boss', 'boss@tus.test', 'pass-1234-strong')


class TestRegisterPayment:
    def test_partial_then_balance(self, invoice):
        invoice.register_payment(Decimal('400'), method='virement')
        invoice.refresh_from_db()
        assert invoice.status == Invoice.InvoiceStatus.PARTIAL
        assert invoice.remaining_due == Decimal('600.00')

        invoice.register_payment(Decimal('600'), method='cheque')
        invoice.refresh_from_db()
        assert invoice.status == Invoice.InvoiceStatus.PAID
        assert invoice.remaining_due == Decimal('0.00')
        assert len(invoice.payment_audit_trail) == 2

    def test_overpayment_refused(self, invoice):
        with pytest.raises(ValueError):
            invoice.register_payment(Decimal('1000.01'))

    def test_credit_note_status_never_auto(self, invoice):
        invoice.status = Invoice.InvoiceStatus.AVOIR
        invoice.amount_paid = Decimal('1000')
        assert invoice.status_for_amount_paid() is None


class TestStripeBalancePayment:
    def test_paying_remaining_balance_marks_paid(self, invoice):
        invoice.register_payment(Decimal('300'))
        # Session Stripe pour le solde : marquée is_partial par la vue de paiement.
        ok = StripePaymentService._handle_invoice_paid(
            {'invoice_id': str(invoice.pk), 'is_partial': 'true'},
            {'id': 'cs_test', 'amount_total': 70000},
        )
        assert ok
        invoice.refresh_from_db()
        assert invoice.status == Invoice.InvoiceStatus.PAID
        assert invoice.amount_paid == Decimal('1000.00')


class TestInvoiceDocuments:
    def test_pdf_html_shows_paid_and_remaining(self, invoice):
        invoice.register_payment(Decimal('250'))
        html = render_to_string('factures/invoice_pdf.html', {'invoice': invoice, 'branding': {}})
        assert 'Déjà réglé' in html and 'Reste à payer' in html and '750,00' in html.replace('.', ',')

    def test_email_goes_to_invoice_client_without_quote(self, invoice, settings):
        settings.BREVO_API_KEY = ''
        settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
        invoice.register_payment(Decimal('250'))
        from apps.factures.services import PremiumEmailService
        assert PremiumEmailService().send_invoice_notification(invoice)
        recipients = [r for m in mail.outbox for r in m.to]
        assert 'jeanne@client.test' in recipients


class TestAdminRegisterPaymentAction:
    def test_action_records_payment(self, client, admin_user, invoice, monkeypatch):
        from apps.factures.admin import InvoiceAdmin
        monkeypatch.setattr(InvoiceAdmin, '_send_one', lambda *a, **k: True)
        request_user = admin_user
        from django.test import RequestFactory
        from django.contrib.admin.sites import site
        from django.contrib.messages.storage.fallback import FallbackStorage
        rf = RequestFactory()
        req = rf.post('/', {
            'action': 'register_payment', '_selected_action': [invoice.pk], 'apply': '1',
            'amount': '400.00', 'method': 'virement', 'comment': 'acompte', 'resend': '',
        })
        req.user = request_user
        req.session = {}
        req._messages = FallbackStorage(req)
        model_admin = InvoiceAdmin(Invoice, site)
        model_admin.register_payment(req, Invoice.objects.filter(pk=invoice.pk))
        invoice.refresh_from_db()
        assert invoice.status == Invoice.InvoiceStatus.PARTIAL
        assert invoice.amount_paid == Decimal('400.00')
        assert invoice.paid_by == admin_user


class TestFileMagic:
    def test_pdf_ok_and_spoof_refused(self):
        assert validate_file_magic(SimpleUploadedFile('a.pdf', b'%PDF-1.7 ...'), '.pdf')
        assert not validate_file_magic(SimpleUploadedFile('a.pdf', b'MZ\x90\x00exe'), '.pdf')

    def test_svg_with_script_refused(self):
        safe = b'<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>'
        evil = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"></svg>'
        assert validate_file_magic(SimpleUploadedFile('a.svg', safe), '.svg')
        assert not validate_file_magic(SimpleUploadedFile('a.svg', evil), '.svg')

    def test_cursor_rewound(self):
        f = SimpleUploadedFile('a.png', b'\x89PNG\r\n\x1a\nrest')
        validate_file_magic(f, '.png')
        assert f.read(4) == b'\x89PNG'


class TestInvoiceNumbering:
    def test_counter_past_999_is_numeric(self, client_profile):
        inv = Invoice.objects.create(client=client_profile)
        prefix = inv.number.rsplit('-', 1)[0]
        Invoice.objects.filter(pk=inv.pk).update(number=f'{prefix}-999')
        other = Invoice.objects.create(client=client_profile)
        assert other.number == f'{prefix}-1000'
        third = Invoice.objects.create(client=client_profile)
        assert third.number == f'{prefix}-1001'


class TestDunning:
    def _overdue(self, invoice, days):
        from datetime import timedelta
        from django.utils import timezone
        Invoice.objects.filter(pk=invoice.pk).update(
            due_date=timezone.localdate() - timedelta(days=days))
        invoice.refresh_from_db()
        return invoice

    def test_level_progression_and_gap(self, invoice):
        from datetime import timedelta
        from django.utils import timezone
        from apps.factures.management.commands.send_invoice_reminders import next_reminder_level
        today = timezone.localdate()
        inv = self._overdue(invoice, 1)
        assert next_reminder_level(inv, today) is None  # trop tôt
        inv = self._overdue(invoice, 60)
        assert next_reminder_level(inv, today) == 1  # jamais un dernier rappel d'emblée
        inv.last_reminder_level, inv.last_reminder_date = 1, today - timedelta(days=2)
        assert next_reminder_level(inv, today) is None  # écart minimal
        inv.last_reminder_date = today - timedelta(days=8)
        assert next_reminder_level(inv, today) == 2
        inv.last_reminder_level = 0
        inv.last_reminder_date = None
        inv = self._overdue(invoice, 200)
        assert next_reminder_level(inv, today) is None  # trop ancienne : suivi manuel

    def test_command_sends_and_records(self, invoice, settings):
        from django.core.management import call_command
        settings.BREVO_API_KEY = ''
        settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
        invoice.register_payment(Decimal('100'))
        self._overdue(invoice, 5)
        call_command('send_invoice_reminders')
        invoice.refresh_from_db()
        assert invoice.last_reminder_level == 1 and invoice.reminder_count == 1
        sent = [m for m in mail.outbox if 'jeanne@client.test' in m.to]
        assert sent and sent[0].subject.startswith('Rappel') and '900' in sent[0].subject
        mail.outbox.clear()
        call_command('send_invoice_reminders')  # même jour : rien de plus
        assert not [m for m in mail.outbox if 'jeanne@client.test' in m.to]

    def test_paid_invoice_never_reminded(self, invoice, settings):
        from django.core.management import call_command
        settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
        invoice.register_payment(Decimal('1000'))
        self._overdue(invoice, 20)
        call_command('send_invoice_reminders')
        assert not mail.outbox


class TestSchedules:
    def test_ensure_schedules_idempotent(self, db):
        from django.core.management import call_command
        from django_q.models import Schedule
        call_command('ensure_schedules')
        call_command('ensure_schedules')
        names = set(Schedule.objects.values_list('name', flat=True))
        assert {'resend_unsent_simulator_reports', 'sync_google_reviews',
                'audit_portfolio_projects', 'send_invoice_reminders'} <= names
        assert Schedule.objects.count() == 4
