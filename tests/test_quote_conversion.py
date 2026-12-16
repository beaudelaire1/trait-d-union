"""Conversions depuis la liste des devis et les autres entrées du back-office."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib import messages
from django.db import connection, connections
from django.urls import reverse
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.audit.models import AuditLog
from apps.clients.models import ClientProfile
from apps.devis.models import Quote, QuoteItem, QuoteValidation
from apps.devis.services import QuoteAlreadyInvoicedError, create_invoice_from_quote
from apps.factures.models import Invoice

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff(client, admin_user):
    client.force_login(admin_user)
    session = client.session
    session[DEVICE_ID_SESSION_KEY] = TOTPDevice.objects.create(user=admin_user).persistent_id
    session.save()
    return client


def make_quote(status):
    profile = ClientProfile.objects.create(full_name="Client test", email="test@example.invalid")
    quote = Quote.objects.create(client=profile, status=status)
    QuoteItem.objects.create(quote=quote, description="Service", quantity=2, unit_price=Decimal("45.50"))
    return quote


def action(staff, *quotes, name="action_convert_to_invoice", **fields):
    return staff.post(reverse("admin:devis_quote_changelist"), {
        "action": name, "_selected_action": [q.pk for q in quotes], **fields,
    })


def feedback(response):
    return [(m.level, str(m)) for m in messages.get_messages(response.wsgi_request)]


@pytest.mark.parametrize("status", ["draft", "sent", "validated", "rejected", "invoiced"])
def test_non_billable_quote_shows_warning_without_writing(staff, status):
    quote = make_quote(status)
    response = action(staff, quote, index=0)
    assert response.status_code == 302
    assert response.url == reverse("admin:devis_quote_changelist")
    notices = feedback(response)
    assert len(notices) == 1
    assert notices[0][0] == messages.WARNING
    assert quote.number in notices[0][1]
    if status == "draft":
        assert "Brouillon" in notices[0][1] and "accord hors plateforme" in notices[0][1]
    quote.refresh_from_db()
    assert quote.status == status
    assert not quote.invoices.exists()


def test_mixed_selection_and_repeated_conversion(staff):
    accepted, draft = make_quote("accepted"), make_quote("draft")
    response = action(staff, draft, accepted)
    assert {level for level, _ in feedback(response)} == {messages.WARNING, messages.SUCCESS}
    accepted.refresh_from_db()
    assert accepted.status == "invoiced"
    invoice = accepted.invoices.get()
    assert invoice.client_id == accepted.client_id
    assert invoice.status == "draft"
    assert invoice.total_ttc == Decimal("91.00")
    assert invoice.invoice_items.get().description == "Service"
    assert not draft.invoices.exists()
    action(staff, accepted)
    assert accepted.invoices.count() == 1


def test_existing_invoice_wins_even_with_stale_status(staff):
    quote = make_quote("accepted")
    Invoice.objects.create(quote=quote)
    response = action(staff, quote)
    assert "déjà" in feedback(response)[0][1]
    assert quote.invoices.count() == 1


def test_publish_only_converted_quotes(staff):
    draft, accepted = make_quote("draft"), make_quote("accepted")
    with (
        patch("apps.devis.admin.QuoteAdmin._publish_to_portal", return_value=True) as publish_quote,
        patch("apps.factures.admin.publish_invoice_to_portal", return_value=True) as publish_invoice,
    ):
        response = action(staff, draft, accepted, name="action_convert_to_invoice_and_publish")
    assert response.status_code == 302
    publish_quote.assert_called_once_with(accepted, response.wsgi_request)
    publish_invoice.assert_called_once_with(accepted.invoices.get(), response.wsgi_request)
    assert not draft.invoices.exists()


def test_failure_rolls_back_just_one_quote(staff):
    other, failed = make_quote("accepted"), make_quote("accepted")
    original_save = Invoice.save

    def fail_one(invoice, *args, **kwargs):
        original_save(invoice, *args, **kwargs)
        if invoice.quote_id == failed.pk:
            raise RuntimeError("internal detail")

    with patch.object(Invoice, "save", fail_one):
        response = action(staff, failed, other)
    assert {level for level, _ in feedback(response)} == {messages.ERROR, messages.SUCCESS}
    assert "internal detail" not in str(feedback(response))
    failed.refresh_from_db()
    assert failed.status == "accepted" and not failed.invoices.exists()
    assert other.invoices.count() == 1


def preview(staff, *quotes):
    response = action(staff, *quotes, name="action_invoice_offline", index=0)
    assert response.status_code == 200
    assert "Facturer les devis cochés" in response.content.decode()
    return {f"{q.pk}-revision": form["revision"].value() for q, form in response.context_data["rows"]}


@pytest.mark.parametrize("status", ["draft", "sent", "validated"])
def test_offline_agreement_is_explicit_and_audited(staff, admin_user, status):
    quote, other = make_quote(status), make_quote("draft")
    pending = QuoteValidation.create_for_quote(quote)
    fields = preview(staff, quote, other)
    assert not Invoice.objects.exists()
    fields[f"{quote.pk}-confirmed"] = "yes"
    fields[f"{quote.pk}-reference"] = "Bon signé 42"
    response = action(staff, quote, other, name="action_invoice_offline", confirm_offline="yes", **fields)
    assert response.status_code == 302
    quote.refresh_from_db()
    assert quote.status == "invoiced" and quote.signed_at is None
    assert not other.invoices.exists()
    pending.refresh_from_db()
    assert pending.is_expired and not pending.is_confirmed
    invoice = quote.invoices.get()
    assert invoice.status == "draft" and invoice.total_ttc == Decimal("91.00")
    entry = AuditLog.objects.get(action_type="quote_accepted", object_id=quote.pk)
    assert entry.actor == admin_user
    assert entry.metadata["previous_status"] == status
    assert entry.metadata["reference"] == "Bon signé 42"
    assert entry.metadata["invoice_id"] == invoice.pk
    action(staff, quote, name="action_invoice_offline", confirm_offline="yes", **fields)
    assert quote.invoices.count() == 1
    assert AuditLog.objects.filter(action_type="quote_accepted", object_id=quote.pk).count() == 1


@pytest.mark.parametrize("change", ["line", "rejected", "no_confirmation", "tampered"])
def test_offline_requires_confirmation_for_the_current_quote(staff, change):
    quote = make_quote("draft")
    fields = preview(staff, quote)
    if change != "no_confirmation":
        fields[f"{quote.pk}-confirmed"] = "yes"
    if change == "line":
        quote.quote_items.update(unit_price=Decimal("20.00"))
    elif change == "rejected":
        Quote.objects.filter(pk=quote.pk).update(status="rejected")
    elif change == "tampered":
        fields[f"{quote.pk}-revision"] = "wrong"
    response = action(staff, quote, name="action_invoice_offline", confirm_offline="yes", **fields)
    assert feedback(response)[0][0] == messages.WARNING
    assert not quote.invoices.exists()
    assert not AuditLog.objects.filter(action_type="quote_accepted").exists()


@pytest.mark.django_db(
    transaction=True,
    available_apps=["apps.devis", "apps.clients", "apps.factures", "apps.einvoicing", "services"],
)
def test_two_concurrent_conversions_create_one_invoice():
    if not connection.features.has_select_for_update:
        pytest.skip("Le test de concurrence requiert le verrouillage des lignes.")
    quote = make_quote("accepted")
    ready = Barrier(2, timeout=10)

    def convert():
        try:
            loaded = Quote.objects.get(pk=quote.pk)
            ready.wait()
            create_invoice_from_quote(loaded)
            return "created"
        except QuoteAlreadyInvoicedError:
            return "duplicate"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(convert) for _ in range(2)]
        assert sorted(f.result(timeout=15) for f in futures) == ["created", "duplicate"]
    assert quote.invoices.count() == 1


def test_admin_conversion_endpoint_requires_post_and_handles_draft(staff):
    quote = make_quote("draft")
    url = reverse("admin:quote-convert-invoice", args=[quote.pk])
    assert staff.get(url).status_code == 405
    response = staff.post(url)
    assert response.url == reverse("admin:devis_quote_change", args=[quote.pk])
    assert feedback(response)[0][0] == messages.WARNING
    assert not quote.invoices.exists()


def test_editor_cannot_promote_a_draft_while_converting(staff):
    quote = make_quote("draft")
    response = staff.post(reverse("devis:admin_quote_edit", args=[quote.pk]), {
        "_action": "convert_invoice", "client": quote.client_id, "status": "accepted",
        "issue_date": quote.issue_date, "valid_until": quote.valid_until,
        "initial-issue_date": quote.issue_date,
    })
    assert response.status_code == 200 and "modifications" in response.content.decode()
    quote.refresh_from_db()
    assert quote.status == "draft" and not quote.invoices.exists()


def test_editor_converts_saved_quote_once(staff):
    quote = make_quote("accepted")
    url = reverse("devis:admin_quote_edit", args=[quote.pk])
    data = {
        "_action": "convert_invoice", "client": quote.client_id, "status": quote.status,
        "issue_date": quote.issue_date, "valid_until": quote.valid_until,
        "initial-issue_date": quote.issue_date,
    }
    response = staff.post(url, data)
    assert response.url == reverse("admin:factures_invoice_change", args=[quote.invoices.get().pk])
    staff.post(url, data)
    quote.refresh_from_db()
    assert quote.status == "invoiced" and quote.invoices.count() == 1


def test_invoice_archive_distinguishes_pdf_failure(staff):
    quote = make_quote("accepted")
    with patch.object(Invoice, "generate_pdf", side_effect=RuntimeError("internal detail")):
        response = staff.post(reverse("factures:create", args=[quote.pk]), follow=True)
    assert response.status_code == 200
    html = response.content.decode()
    assert quote.invoices.get().number in html and "PDF reste à générer" in html
    assert "internal detail" not in html


def test_staff_without_invoice_permission_cannot_convert(staff, admin_user):
    from django.contrib.auth.models import Permission

    admin_user.is_superuser = False
    admin_user.save(update_fields=["is_superuser"])
    admin_user.user_permissions.add(Permission.objects.get(codename="change_quote"))
    quote = make_quote("accepted")
    response = staff.get(reverse("admin:devis_quote_changelist"))
    assert response.status_code == 200
    assert b"action_invoice_offline" not in response.content
    assert b"action_convert_to_invoice" not in response.content
    assert staff.post(reverse("factures:create", args=[quote.pk])).status_code == 403
    assert not quote.invoices.exists()


def test_pending_code_cannot_reopen_an_invoiced_quote(staff):
    from apps.devis.application.quote_validation import (
        QuoteValidationExpiredError,
        confirm_quote_validation_code,
    )

    quote = make_quote("sent")
    pending = QuoteValidation.create_for_quote(quote)
    fields = preview(staff, quote)
    fields[f"{quote.pk}-confirmed"] = "yes"
    action(staff, quote, name="action_invoice_offline", confirm_offline="yes", **fields)
    with pytest.raises(QuoteValidationExpiredError):
        confirm_quote_validation_code(validation=pending, submitted_code=pending.code)
    pending.refresh_from_db()
    quote.refresh_from_db()
    assert not pending.is_confirmed
    assert quote.status == "invoiced" and quote.invoices.count() == 1
