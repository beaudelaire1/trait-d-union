"""
Configuration de l'administration pour l'app ``factures``.

Cette configuration permet de générer des PDF pour les factures sélectionnées
directement depuis la liste dans l'admin et de visualiser les attributs
principaux (numéro, devis associé, montant, date).
"""

import logging
from decimal import Decimal

from django.contrib import admin, messages
from django.template.response import TemplateResponse
from django.utils.html import format_html
from django import forms
from django.urls import reverse

from .models import Invoice, InvoiceItem
from .services import PremiumEmailService
from apps.clients.models import ClientDocument, ClientNotification

logger = logging.getLogger(__name__)


class RegisterPaymentForm(forms.Form):
    """Formulaire intermédiaire de l'action « Enregistrer un paiement »."""

    METHODS = [
        ("virement", "Virement"),
        ("cheque", "Chèque"),
        ("especes", "Espèces"),
        ("carte", "Carte bancaire"),
        ("autre", "Autre"),
    ]

    amount = forms.DecimalField(
        label="Montant encaissé (€)", max_digits=10, decimal_places=2,
        min_value=Decimal("0.01"),
    )
    method = forms.ChoiceField(label="Mode de paiement", choices=METHODS)
    comment = forms.CharField(label="Commentaire", required=False, max_length=255)
    resend = forms.BooleanField(
        label="Renvoyer la facture à jour au client (avec le reste à payer)",
        required=False, initial=True,
    )

    def __init__(self, *args, invoice: Invoice, **kwargs):
        super().__init__(*args, **kwargs)
        self.invoice = invoice

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount > self.invoice.remaining_due:
            raise forms.ValidationError(
                f"Le montant dépasse le reste à payer ({self.invoice.remaining_due} €)."
            )
        return amount


class InvoiceAdminForm(forms.ModelForm):
    """Custom admin form for Invoice with Textarea for notes field."""
    
    notes = forms.CharField(
        label="Notes",
        widget=forms.Textarea(attrs={'cols': 80, 'rows': 15}),
        required=False,
        help_text="Notes pour la facture"
    )
    
    class Meta:
        model = Invoice
        fields = '__all__'


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    form = InvoiceAdminForm
    list_display = ("number", "client_name", "status", "lifecycle_state", "issue_date", "total_ttc", "pdf_link")
    list_filter = ("status", "lifecycle_state", "transaction_type", "is_credit_note", "issue_date")
    search_fields = ("number", "client__full_name", "quote__client__full_name", "buyer_reference", "purchase_order_ref")
    autocomplete_fields = ("client",)
    raw_id_fields = ("quote", "credit_note_for")
    fieldsets = (
        (None, {
            "fields": ("quote", "client", "command_ref", "number", "issue_date", "due_date", "status"),
        }),
        ("E-invoicing FR (2026/2027)", {
            "fields": (
                "invoice_type_code",
                "transaction_type",
                "vat_payment_basis",
                ("delivery_date", "delivery_period_start", "delivery_period_end"),
                ("buyer_reference", "purchase_order_ref", "contract_ref"),
                "currency_code",
                "lifecycle_state",
                ("is_credit_note", "credit_note_for"),
            ),
            "description": (
                "Mentions obligatoires dès le 1er sept 2026 (réception) "
                "et 1er sept 2027 (émission TPE). Le SIREN du client est "
                "tiré automatiquement de sa fiche."
            ),
        }),
        ("Totaux", {
            "fields": ("total_ht", "tva", "total_ttc", "discount", "amount"),
        }),
        ("Notes & PDF", {
            "fields": ("notes", "payment_terms", "pdf"),
        }),
        ("Paiement", {
            "fields": (
                ("amount_paid", "reste_a_payer", "paid_at"),
                ("paid_by", "payment_proof"),
            ),
            "description": (
                "Pour un encaissement, préférez l'action « 💶 Enregistrer un paiement » "
                "(liste des factures) : statut, historique et renvoi au client sont gérés. "
                "Modifier le montant ici met aussi le statut à jour."
            ),
        }),
        ("Historique Stripe & relances", {
            "fields": (
                "stripe_checkout_session_id",
                "payment_audit_trail",
                ("last_reminder_level", "last_reminder_date", "reminder_count", "dunning_completed"),
            ),
            "classes": ("collapse",),
        }),
    )

    @admin.display(description="Reste à payer")
    def reste_a_payer(self, obj):
        return f"{obj.remaining_due} €" if obj.pk else "—"

    @admin.display(description="Client", ordering="client__full_name")
    def client_name(self, obj):
        if obj.client:
            return obj.client.full_name
        if obj.quote and obj.quote.client:
            return obj.quote.client.full_name
        return "—"
    readonly_fields = ("total_ht", "tva", "total_ttc", "issue_date", "created_at", "reste_a_payer")
    actions = [
        "register_payment",
        "generate_pdfs",
        "generate_facturx_pdfs",
        "send_invoices",
        "generate_pdfs_and_publish",
        "send_invoices_and_publish",
    ]

    class InvoiceItemInline(admin.TabularInline):
        model = InvoiceItem
        extra = 1
        fields = (
            "description",
            "quantity",
            "unit_code",
            "unit_price",
            "vat_category_code",
            "vat_exemption_reason_code",
            "tax_rate",
            "line_discount",
            "total_ht",
            "total_tva",
            "total_ttc",
        )
        readonly_fields = ("total_ht", "total_tva", "total_ttc")

    inlines = [InvoiceItemInline]

    def save_formset(self, request, form, formset, change):
        instances = formset.save()
        if formset.model is InvoiceItem:
            form.instance.compute_totals()
        return instances

    def generate_pdfs(self, request, queryset):
        """Action admin pour générer les fichiers PDF des factures sélectionnées."""
        count = 0
        for invoice in queryset:
            # recalculer les totaux avant génération
            invoice.compute_totals()
            invoice.generate_pdf()
            invoice.save()
            count += 1
        self.message_user(request, f"{count} facture(s) convertie(s) en PDF.")
    generate_pdfs.short_description = "Générer les PDF pour les factures sélectionnées"

    @admin.action(description="🇫🇷 Générer en Factur-X (PDF/A-3 + XML CII, conforme EN 16931)")
    def generate_facturx_pdfs(self, request, queryset):
        """Action admin Phase 2 — produit un Factur-X (PDF/A-3 + XML CII embarqué).

        Le rendu visuel reste identique au PDF classique. Seule la "couche
        machine" est ajoutée (XML embarqué + métadonnées XMP PDF/A-3).
        """
        ok = 0
        ko = 0
        for invoice in queryset:
            try:
                invoice.compute_totals()
                invoice.generate_pdf(attach=True, format="facturx")
                invoice.save()
                ok += 1
            except Exception as exc:  # noqa: BLE001
                ko += 1
                self.message_user(
                    request,
                    f"Facture {invoice.number}: échec Factur-X — {exc}",
                    level=messages.ERROR,
                )
        if ok:
            self.message_user(
                request,
                f"✅ {ok} facture(s) convertie(s) en Factur-X (PDF/A-3 + XML CII).",
                level=messages.SUCCESS,
            )
        if ko:
            self.message_user(
                request,
                f"⚠️ {ko} facture(s) en échec — voir messages d'erreur.",
                level=messages.WARNING,
            )

    @admin.action(description="📄 Générer les PDF et publier sur portail")
    def generate_pdfs_and_publish(self, request, queryset):
        published = 0
        for invoice in queryset:
            invoice.compute_totals()
            invoice.generate_pdf(attach=True)
            invoice.save()
            if publish_invoice_to_portal(invoice, request):
                published += 1
        self.message_user(request, f"PDF générés. {published} publié(s) sur le portail.", level=messages.SUCCESS)

    def pdf_link(self, obj: Invoice) -> str:
        """Retourne un lien vers la vue download si un PDF existe."""
        if obj.pdf:
            url = reverse("factures:download", args=[obj.pk])
            return format_html("<a href='{}' target='_blank'>Ouvrir</a>", url)
        return "–"
    pdf_link.short_description = "PDF"

    def _send_one(self, request, invoice, email_service) -> bool:
        """Régénère le PDF, envoie la facture et la passe en « Envoyée ».

        Retourne False (avec un message explicite) si l'envoi échoue : avant,
        l'échec était avalé et compté comme un succès.
        """
        try:
            invoice.compute_totals()
            invoice.generate_pdf(attach=True)
            sent = email_service.send_invoice_notification(invoice)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Envoi facture %s échoué", invoice.number)
            sent, reason = False, str(exc)
        else:
            reason = "le service d'email a refusé l'envoi (voir les logs)"
        if not sent:
            self.message_user(
                request, f"Facture {invoice.number} : envoi échoué — {reason}.",
                level=messages.ERROR,
            )
            return False
        if invoice.status == Invoice.InvoiceStatus.DRAFT:
            # Indispensable : la page de paiement en ligne refuse les brouillons.
            invoice.status = Invoice.InvoiceStatus.SENT
            invoice.save(update_fields=["status"])
        return True

    def send_invoices(self, request, queryset):
        """Action admin pour envoyer les factures sélectionnées par e‑mail."""
        email_service = PremiumEmailService()
        count = sum(self._send_one(request, invoice, email_service) for invoice in queryset)
        if count:
            self.message_user(request, f"{count} facture(s) envoyée(s) par e‑mail.", level=messages.SUCCESS)
    send_invoices.short_description = "Envoyer les factures sélectionnées par e‑mail"

    @admin.action(description="📧 Envoyer les factures et publier sur portail")
    def send_invoices_and_publish(self, request, queryset):
        published = sent = 0
        email_service = PremiumEmailService()
        for invoice in queryset:
            if not self._send_one(request, invoice, email_service):
                continue
            sent += 1
            if publish_invoice_to_portal(invoice, request):
                published += 1
        if sent:
            self.message_user(
                request,
                f"{sent} facture(s) envoyée(s). {published} publiée(s) sur le portail.",
                level=messages.SUCCESS,
            )

    @admin.action(description="💶 Enregistrer un paiement (partiel ou total)")
    def register_payment(self, request, queryset):
        """Saisie d'un encaissement, puis renvoi optionnel de la facture à jour."""
        if queryset.count() != 1:
            self.message_user(
                request, "Sélectionnez une seule facture pour enregistrer un paiement.",
                level=messages.WARNING,
            )
            return None
        invoice = queryset.first()
        if "apply" in request.POST:
            form = RegisterPaymentForm(request.POST, invoice=invoice)
            if form.is_valid():
                data = form.cleaned_data
                invoice.register_payment(
                    data["amount"], user=request.user, method=data["method"],
                    comment=data["comment"],
                )
                self.message_user(
                    request,
                    f"Paiement de {data['amount']} € enregistré sur {invoice.number} — "
                    f"statut « {invoice.get_status_display()} », reste {invoice.remaining_due} €.",
                    level=messages.SUCCESS,
                )
                if data["resend"]:
                    self._send_one(request, invoice, PremiumEmailService())
                    if invoice.client and invoice.client.has_portal_access:
                        publish_invoice_to_portal(invoice, request)
                return None
        else:
            form = RegisterPaymentForm(invoice=invoice, initial={"amount": invoice.remaining_due})
        context = {
            **self.admin_site.each_context(request),
            "title": f"Enregistrer un paiement — {invoice.number}",
            "invoice": invoice,
            "form": form,
            "opts": self.model._meta,
            "action_checkbox_name": admin.helpers.ACTION_CHECKBOX_NAME,
        }
        return TemplateResponse(request, "admin/factures/register_payment.html", context)

    def save_model(self, request, obj, form, change):
        # Saisie manuelle du montant encaissé : statut aligné automatiquement,
        # sauf si l'utilisateur a lui-même changé le statut.
        if "amount_paid" in form.changed_data and "status" not in form.changed_data:
            new_status = obj.status_for_amount_paid()
            if new_status and new_status != obj.status:
                obj.status = new_status
                self.message_user(
                    request,
                    f"Statut mis à jour : « {obj.get_status_display()} » "
                    f"(reste à payer {obj.remaining_due} €).",
                    level=messages.INFO,
                )
        super().save_model(request, obj, form, change)


def publish_invoice_to_portal(invoice: Invoice, request=None) -> bool:
    """Publie le PDF de facture dans le portail client (ClientDocument + notification)."""
    try:
        client = invoice.client
        if not client or not client.email:
            if request:
                messages.warning(
                    request,
                    "Portail: client ou email manquant sur la facture",
                )
            return False

        if not client.has_portal_access:
            if request:
                messages.warning(
                    request,
                    f"Portail: {client.email} n'a pas de compte portail.",
                )
            return False

        if not invoice.pdf:
            invoice.generate_pdf(attach=True)

        title = f"Facture {invoice.number or invoice.id}"
        doc, created = ClientDocument.objects.get_or_create(
            client=client,
            title=title,
            defaults={
                "document_type": "facture",
                "file": invoice.pdf,
                "notes": "Facture publiée depuis l'admin",
            },
        )
        if not created:
            doc.file = invoice.pdf
            doc.save(update_fields=["file"])

        ClientNotification.objects.create(
            client=client,
            notification_type="invoice",
            title=title,
            message="Nouvelle facture disponible dans votre portail client.",
            related_url="/account/documents/",
        )
        return True
    except Exception:
        return False
