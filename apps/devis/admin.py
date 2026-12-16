from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from apps.clients.models import ClientDocument, ClientNotification
from .invoice_actions import can_invoice, invoice_for_staff
from .models import Quote, QuoteItem
from .services import OFFLINE_STATUSES, OfflineAgreement, quote_revision


class OfflineInvoiceForm(forms.Form):
    revision = forms.CharField(widget=forms.HiddenInput)
    confirmed = forms.BooleanField(label="Je confirme avoir reçu l’accord du client")
    reference = forms.CharField(
        label="Référence de l’accord (facultatif)", max_length=255, required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Courriel, bon signé…"}),
    )


class QuoteAdminForm(forms.ModelForm):
    """Custom admin form for Quote with Textarea for notes field."""
    
    notes = forms.CharField(
        label="Notes internes",
        widget=forms.Textarea(attrs={'cols': 80, 'rows': 15}),
        required=False,
        help_text="Notes internes pour le devis"
    )
    
    class Meta:
        model = Quote
        fields = '__all__'


class QuoteItemInline(admin.TabularInline):
    """Lignes de devis *incluses* dans la fiche devis (comme une facture).

    Exigence : ne pas avoir une section/liste séparée "lignes de devis" dans
    l'admin. Les lignes se gèrent directement dans le devis.
    """

    model = QuoteItem
    extra = 1
    autocomplete_fields = ("service",)
    fields = ("service", "description", "quantity", "unit_price", "tax_rate", "line_discount")


@admin.register(Quote)
class QuoteAdmin(admin.ModelAdmin):
    form = QuoteAdminForm
    list_display = ("number", "client", "status", "total_ttc", "pdf_link")
    inlines = [QuoteItemInline]

    def save_related(self, request, form, formsets, change):
        """Recalcule les totaux après sauvegarde des lignes de devis."""
        super().save_related(request, form, formsets, change)
        form.instance.compute_totals()

    actions = [
        "action_generate_pdf",
        "action_convert_to_invoice",
        "action_invoice_offline",
        "action_send_quote_email",
        "action_validate_and_create_account",
        "action_generate_pdf_and_publish",
        "action_send_quote_email_and_publish",
        "action_convert_to_invoice_and_publish",
    ]

    def pdf_link(self, obj: Quote) -> str:
        """Retourne un lien vers la vue de téléchargement du PDF (généré à la volée)."""
        url = reverse("devis:download", args=[obj.pk])
        return format_html("<a href='{}' target='_blank'>Ouvrir</a>", url)
    pdf_link.short_description = "PDF"

    def get_urls(self):
        urls = super().get_urls()
        custom = [
            path(
                "<int:pk>/generate-pdf/",
                self.admin_site.admin_view(self._view_generate_pdf),
                name="quote-generate-pdf",
            ),
            path(
                "<int:pk>/send-email/",
                self.admin_site.admin_view(self._view_send_email),
                name="quote-send-email",
            ),
            path(
                "<int:pk>/convert-invoice/",
                self.admin_site.admin_view(self._view_convert_invoice),
                name="quote-convert-invoice",
            ),
        ]
        return custom + urls

    def _view_generate_pdf(self, request, pk: int):
        quote = get_object_or_404(Quote, pk=pk)
        quote.generate_pdf(attach=True)
        self.message_user(request, "PDF devis généré.", level=messages.SUCCESS)
        self._publish_to_portal(quote, request)
        return redirect(reverse("admin:devis_quote_change", args=[quote.pk]))

    def _view_send_email(self, request, pk: int):
        from core.tasks import async_send_quote_email
        quote = get_object_or_404(Quote, pk=pk)
        if not quote.pdf:
            quote.generate_pdf(attach=True)
        async_send_quote_email(quote.pk)
        self.message_user(request, "Email devis en cours d'envoi.", level=messages.SUCCESS)
        self._publish_to_portal(quote, request)
        return redirect(reverse("admin:devis_quote_change", args=[quote.pk]))

    def has_invoice_permission(self, request):
        return can_invoice(request.user)

    @method_decorator(require_POST)
    def _view_convert_invoice(self, request, pk: int):
        quote = get_object_or_404(Quote, pk=pk)
        result = invoice_for_staff(request, quote)
        if result is None:
            return redirect("admin:devis_quote_change", quote.pk)
        self._publish_to_portal(result.quote, request)
        return redirect("admin:factures_invoice_change", result.invoice.pk)

    @admin.action(description="📄 Générer le devis en PDF")
    def action_generate_pdf(self, request, queryset):
        for quote in queryset:
            if hasattr(quote, "generate_pdf"):
                quote.generate_pdf()
        self.message_user(request, "PDF généré.", level=messages.SUCCESS)

    @admin.action(description="✅ Valider le devis → créer le compte client")
    def action_validate_and_create_account(self, request, queryset):
        """Valide les devis sélectionnés (SENT → VALIDATED) et crée le compte client.
        
        Flux complet :
        1. Vérifie que le devis est au statut SENT
        2. Passe en VALIDATED (via validate_quote use case)
        3. Crée le compte User + ClientProfile (via provision_client_account)
        4. Envoie l'email de bienvenue avec mot de passe temporaire
        5. Le client devra changer son mot de passe à la première connexion
        """
        from apps.devis.application.validate_quote_usecase import (
            validate_quote, provision_client_account,
            QuoteValidationError, ClientAccountProvisionError
        )
        
        validated = 0
        accounts_created = 0
        errors = []
        
        for quote in queryset:
            # 1. Valider le devis
            try:
                validate_quote(quote, validated_by=request.user, request=request)
                validated += 1
            except QuoteValidationError as e:
                errors.append(f"{quote.number}: {e}")
                continue
            
            # 2. Créer le compte client (le signal le fait aussi, mais on force ici)
            try:
                result = provision_client_account(quote, request=request)
                if result.is_new:
                    accounts_created += 1
                    self.message_user(
                        request,
                        f"👤 Compte client créé : {result.user.email} "
                        f"(mot de passe temporaire envoyé par email)",
                        level=messages.SUCCESS,
                    )
            except ClientAccountProvisionError as e:
                errors.append(f"{quote.number} (compte): {e}")
            
            # 3. Publier le devis sur le portail
            self._publish_to_portal(quote, request)
        
        if validated:
            self.message_user(
                request,
                f"✅ {validated} devis validé(s). {accounts_created} compte(s) client créé(s).",
                level=messages.SUCCESS,
            )
        for err in errors:
            self.message_user(request, f"⚠️ {err}", level=messages.WARNING)

    @admin.action(description="📄 Générer le devis en PDF et publier sur portail")
    def action_generate_pdf_and_publish(self, request, queryset):
        published = 0
        for quote in queryset:
            if hasattr(quote, "generate_pdf"):
                quote.generate_pdf(attach=True)
                if self._publish_to_portal(quote, request):
                    published += 1
        self.message_user(request, f"PDF généré. {published} publié(s) sur le portail.", level=messages.SUCCESS)

    @admin.action(permissions=["invoice"], description="🧾 Convertir en facture")
    def action_convert_to_invoice(self, request, queryset):
        for quote in queryset:
            invoice_for_staff(request, quote)

    @admin.action(permissions=["invoice"], description="Facturer avec accord hors plateforme")
    def action_invoice_offline(self, request, queryset):
        if request.POST.get("confirm_offline") == "yes":
            for quote in queryset:
                form = OfflineInvoiceForm(request.POST, prefix=str(quote.pk))
                if request.POST.get(form.add_prefix("confirmed")) != "yes":
                    self.message_user(
                        request, f"{quote.number} ignoré, aucun accord confirmé.", level=messages.WARNING,
                    )
                    continue
                if not form.is_valid():
                    self.message_user(
                        request, f"{quote.number} ignoré. Vérifiez la confirmation de l’accord et sa référence.",
                        level=messages.WARNING,
                    )
                    continue
                agreement = OfflineAgreement(
                    actor=request.user,
                    revision=form.cleaned_data["revision"],
                    reference=form.cleaned_data["reference"],
                )
                invoice_for_staff(request, quote, agreement=agreement)
            return None

        rows = []
        for quote in queryset.select_related("client").prefetch_related("quote_items", "invoices"):
            if quote.status not in OFFLINE_STATUSES or quote.invoices.exists():
                self.message_user(
                    request, f"{quote.number} ignoré. L’accord hors plateforme est réservé aux devis "
                    "en brouillon, envoyés ou validés sans facture associée.",
                    level=messages.WARNING,
                )
                continue
            quote.compute_totals(save=False)
            form = OfflineInvoiceForm(prefix=str(quote.pk), initial={"revision": quote_revision(quote)})
            rows.append((quote, form))
        if not rows:
            return None
        return TemplateResponse(request, "devis/confirm_offline_invoice.html", {
            **self.admin_site.each_context(request),
            "title": "Facturer avec accord hors plateforme",
            "opts": self.opts,
            "rows": rows,
            "action_checkbox_name": ACTION_CHECKBOX_NAME,
        })

    @admin.action(permissions=["invoice"], description="🧾 Convertir en facture et publier sur portail")
    def action_convert_to_invoice_and_publish(self, request, queryset):
        from apps.factures.admin import publish_invoice_to_portal

        for quote in queryset:
            result = invoice_for_staff(request, quote)
            if result is None:
                continue
            quote_published = self._publish_to_portal(result.quote, request)
            invoice_published = publish_invoice_to_portal(result.invoice, request)
            if quote_published and invoice_published:
                self.message_user(request, f"{quote.number} et {result.invoice.number} publiés sur le portail.")
            else:
                missing = []
                if not quote_published:
                    missing.append(quote.number)
                if not invoice_published:
                    missing.append(result.invoice.number)
                self.message_user(
                    request, f"Publication sur le portail impossible pour {', '.join(missing)}.",
                    level=messages.WARNING,
                )

    @admin.action(description="📧 Envoyer le devis par email")
    def action_send_quote_email(self, request, queryset):
        from core.tasks import async_send_quote_email
        count = 0
        for quote in queryset:
            if not quote.pdf:
                quote.generate_pdf(attach=True)
            async_send_quote_email(quote.pk)
            count += 1
        self.message_user(request, f"{count} devis en cours d'envoi par email.", level=messages.SUCCESS)

    @admin.action(description="📧 Envoyer le devis et publier sur portail")
    def action_send_quote_email_and_publish(self, request, queryset):
        from core.tasks import async_send_quote_email
        published = 0
        for quote in queryset:
            if not quote.pdf:
                quote.generate_pdf(attach=True)
            async_send_quote_email(quote.pk)
            if self._publish_to_portal(quote, request):
                published += 1
        self.message_user(request, f"Devis en cours d'envoi. {published} publié(s) sur le portail.", level=messages.SUCCESS)

    def _publish_to_portal(self, quote: Quote, request) -> bool:
        """Publie le PDF du devis dans le portail client (ClientDocument + notification)."""
        try:
            client = quote.client
            if not client or not client.email:
                self.message_user(
                    request,
                    "Portail: client ou email manquant sur le devis",
                    level=messages.WARNING,
                )
                return False

            if not client.has_portal_access:
                self.message_user(
                    request,
                    f"Portail: {client.email} n'a pas de compte portail.",
                    level=messages.WARNING,
                )
                return False

            if not quote.pdf:
                quote.generate_pdf(attach=True)

            title = f"Devis {quote.number or quote.id}"
            doc, created = ClientDocument.objects.get_or_create(
                client=client,
                title=title,
                defaults={
                    "document_type": "devis",
                    "file": quote.pdf,
                    "notes": "Devis publié depuis l'admin",
                },
            )
            if not created:
                doc.file = quote.pdf
                doc.save(update_fields=["file"])

            ClientNotification.objects.create(
                client=client,
                notification_type="quote",
                title=title,
                message="Nouveau devis disponible dans votre portail client.",
                related_url="/account/documents/",
            )
            return True
        except Exception:
            return False

# NOTE : on ne register pas QuoteItem pour éviter un menu séparé en admin.
