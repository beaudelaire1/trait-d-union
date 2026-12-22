"""Admin pour les leads."""
from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html
from django.utils import timezone
from .models import Lead, LeadStatus, EmailSubscriber, NewsletterCampaign
from .email_models import BulkEmailRecipient, EmailTemplate, EmailComposition


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = (
        'name', 'email', 'project_type', 'budget',
        'status', 'score_badge', 'client_link', 'attachment_link', 'created_at',
    )
    list_filter = ('status', 'project_type', 'budget', 'created_at', ('attachment', admin.EmptyFieldListFilter))
    search_fields = ('name', 'email', 'message', 'notes')
    readonly_fields = ('created_at', 'converted_to_client', 'converted_at')
    ordering = ('-created_at',)
    date_hierarchy = 'created_at'
    list_editable = ('status',)
    actions = ['action_convert_to_client', 'action_convert_to_client_no_portal', 'action_mark_contacted', 'action_mark_lost']

    def attachment_link(self, obj):
        if obj.attachment:
            return format_html('<a href="{}" target="_blank" class="button">Télécharger</a>', obj.attachment.url)
        return "-"
    attachment_link.short_description = "Pièce jointe"

    def score_badge(self, obj):
        score = obj.score or 0
        if score >= 70:
            color = '#22C55E'
        elif score >= 40:
            color = '#F59E0B'
        else:
            color = '#6B7280'
        return format_html(
            '<span style="background:{};color:white;padding:2px 8px;'
            'border-radius:10px;font-size:11px;font-weight:600;">{}</span>',
            color, score,
        )
    score_badge.short_description = "Score"
    score_badge.admin_order_field = 'score'

    def status_badge(self, obj):
        colors = {
            'new': '#3B82F6',
            'contacted': '#F59E0B',
            'qualified': '#10B981',
            'converted': '#22C55E',
            'lost': '#EF4444',
        }
        color = colors.get(obj.status, '#6B7280')
        return format_html(
            '<span style="background:{}; color:white; padding:3px 10px; '
            'border-radius:12px; font-size:11px; font-weight:600;">{}</span>',
            color, obj.get_status_display(),
        )
    status_badge.short_description = "Statut"

    def client_link(self, obj):
        if obj.converted_to_client:
            url = reverse('admin:clients_clientprofile_change', args=[obj.converted_to_client.pk])
            return format_html(
                '<a href="{}" style="color:#22C55E; font-weight:600;">👤 {}</a>',
                url, obj.converted_to_client.user.get_full_name() or obj.converted_to_client.user.email,
            )
        return "-"
    client_link.short_description = "Client"

    fieldsets = (
        ('Contact', {
            'fields': ('name', 'email')
        }),
        ('Projet', {
            'fields': ('project_type', 'budget', 'message', 'existing_url', 'attachment')
        }),
        ('Pipeline', {
            'fields': ('status', 'notes'),
        }),
        ('Conversion', {
            'fields': ('converted_to_client', 'converted_at'),
            'classes': ('collapse',),
            'description': 'Informations sur la conversion en client (renseigné automatiquement).',
        }),
        ('Métadonnées', {
            'fields': ('created_at',),
            'classes': ('collapse',)
        }),
    )

    # ------------------------------------------------------------------ actions

    @admin.action(description="🎉 Convertir en client (créer compte portail)")
    def action_convert_to_client(self, request, queryset):
        """Convertit les leads sélectionnés en comptes client.

        Crée un User + ClientProfile avec mot de passe temporaire
        et envoie l'email de bienvenue automatiquement.
        """
        from apps.clients.services import create_client_account, ClientAccountError

        converted = 0
        skipped = 0
        errors = []

        for lead in queryset:
            # Déjà converti ?
            if lead.is_converted:
                skipped += 1
                continue

            try:
                result = create_client_account(
                    email=lead.email,
                    full_name=lead.name,
                    send_email=True,
                )

                lead.converted_to_client = result.client_profile
                lead.converted_at = timezone.now()
                lead.status = LeadStatus.CONVERTED
                lead.is_processed = True
                lead.save(update_fields=[
                    'converted_to_client', 'converted_at', 'status', 'is_processed',
                ])
                converted += 1
            except ClientAccountError as e:
                errors.append(f"{lead.name} : {e}")
            except Exception as e:
                errors.append(f"{lead.name} : {e}")

        # Messages
        if converted:
            self.message_user(
                request,
                f"✅ {converted} lead(s) converti(s) en client. "
                f"Email de bienvenue envoyé avec identifiants.",
                level=messages.SUCCESS,
            )
        if skipped:
            self.message_user(
                request,
                f"⏭️ {skipped} lead(s) déjà converti(s), ignoré(s).",
                level=messages.WARNING,
            )
        if errors:
            self.message_user(
                request,
                f"❌ Erreurs : {' | '.join(errors)}",
                level=messages.ERROR,
            )

    @admin.action(description="� Convertir en client (sans portail)")
    def action_convert_to_client_no_portal(self, request, queryset):
        """Crée une fiche ClientProfile sans compte User (pas d'accès portail)."""
        from apps.clients.models import ClientProfile

        converted = 0
        skipped = 0

        for lead in queryset:
            if lead.is_converted:
                skipped += 1
                continue

            client_profile = ClientProfile.objects.create(
                full_name=lead.name,
                email=lead.email,
                phone=str(lead.phone) if lead.phone else '',
            )

            lead.converted_to_client = client_profile
            lead.converted_at = timezone.now()
            lead.status = LeadStatus.CONVERTED
            lead.is_processed = True
            lead.save(update_fields=[
                'converted_to_client', 'converted_at', 'status', 'is_processed',
            ])
            converted += 1

        if converted:
            self.message_user(
                request,
                f"📇 {converted} lead(s) converti(s) en fiche client (sans portail).",
                level=messages.SUCCESS,
            )
        if skipped:
            self.message_user(
                request,
                f"⏭️ {skipped} lead(s) déjà converti(s), ignoré(s).",
                level=messages.WARNING,
            )

    @admin.action(description="�📧 Marquer comme contacté")
    def action_mark_contacted(self, request, queryset):
        updated = queryset.exclude(status=LeadStatus.CONVERTED).update(status=LeadStatus.CONTACTED)
        self.message_user(request, f"{updated} lead(s) marqué(s) comme contacté(s).", level=messages.SUCCESS)

    @admin.action(description="❌ Marquer comme perdu")
    def action_mark_lost(self, request, queryset):
        updated = queryset.exclude(status=LeadStatus.CONVERTED).update(status=LeadStatus.LOST)
        self.message_user(request, f"{updated} lead(s) marqué(s) comme perdu(s).", level=messages.SUCCESS)


@admin.register(EmailTemplate)
class EmailTemplateAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'is_active', 'created_at')
    list_filter = ('category', 'is_active', 'created_at')
    search_fields = ('name', 'subject', 'body_html')
    readonly_fields = ('created_at', 'updated_at')
    ordering = ('category', 'name')
    
    fieldsets = (
        ('Informations', {
            'fields': ('name', 'category', 'is_active')
        }),
        ('Contenu', {
            'fields': ('subject', 'body_html')
        }),
        ('Métadonnées', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )


class BulkEmailRecipientInline(admin.TabularInline):
    """Suivi, en lecture seule, des destinataires d'un envoi groupé."""
    model = BulkEmailRecipient
    fields = ('email', 'status', 'updated_at')
    readonly_fields = fields
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(EmailComposition)
class EmailCompositionAdmin(admin.ModelAdmin):
    list_display = ('subject', 'status_badge', 'to_emails_short', 'created_by', 'created_at', 'compose_link')
    list_filter = ('is_draft', 'created_at', 'sent_at')
    search_fields = ('subject', 'to_emails', 'body_html')
    readonly_fields = ('created_at', 'sent_at')
    ordering = ('-created_at',)
    date_hierarchy = 'created_at'
    change_list_template = 'admin/leads/emailcomposition/change_list.html'
    inlines = [BulkEmailRecipientInline]
    
    def status_badge(self, obj):
        if obj.is_draft:
            return format_html('<span style="color: orange;">📝 Brouillon</span>')
        if obj.sent_at is None:
            return format_html('<span style="color: #0B2DFF;">⏳ Envoi en cours</span>')
        return format_html('<span style="color: green;">✓ Envoyé</span>')
    status_badge.short_description = "Statut"
    
    def to_emails_short(self, obj):
        emails = obj.to_emails[:50]
        if len(obj.to_emails) > 50:
            emails += "..."
        return emails
    to_emails_short.short_description = "Destinataires"
    
    def compose_link(self, obj):
        return format_html(
            '<a href="/tus-gestion-secure/emails/compose/" class="button" style="background: #0B2DFF; color: white; padding: 4px 12px; border-radius: 4px; text-decoration: none;">✉️ Nouveau</a>'
        )
    compose_link.short_description = "Action"
    
    fieldsets = (
        ('Destinataires', {
            'fields': ('to_emails', 'cc_emails', 'bcc_emails')
        }),
        ('Contenu', {
            'fields': ('subject', 'body_html', 'template_used')
        }),
        ('Métadonnées', {
            'fields': ('created_by', 'created_at', 'sent_at', 'is_draft'),
            'classes': ('collapse',)
        }),
    )


@admin.register(EmailSubscriber)
class EmailSubscriberAdmin(admin.ModelAdmin):
    list_display = ('email', 'source', 'source_detail', 'is_active', 'created_at')
    list_filter = ('source', 'is_active', 'created_at')
    search_fields = ('email', 'source_detail')
    readonly_fields = ('created_at',)
    ordering = ('-created_at',)
    date_hierarchy = 'created_at'
    actions = ['action_deactivate', 'action_export_emails']

    @admin.action(description="🚫 Désactiver les abonnés sélectionnés")
    def action_deactivate(self, request, queryset):
        updated = queryset.update(is_active=False)
        self.message_user(request, f"{updated} abonné(s) désactivé(s).", level=messages.SUCCESS)

    @admin.action(description="📋 Copier les emails (pour Brevo)")
    def action_export_emails(self, request, queryset):
        emails = ', '.join(queryset.values_list('email', flat=True))
        self.message_user(request, f"Emails : {emails}", level=messages.INFO)


@admin.register(NewsletterCampaign)
class NewsletterCampaignAdmin(admin.ModelAdmin):
    list_display = ('subject', 'status_badge', 'recipients_count', 'sent_count', 'failed_count', 'sent_at', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('subject',)
    readonly_fields = ('status', 'recipients_count', 'sent_count', 'failed_count', 'sent_at', 'created_at')
    ordering = ('-created_at',)
    actions = ['action_send_campaign']

    fieldsets = (
        ('Contenu', {
            'fields': ('subject', 'body_html'),
        }),
        ('Envoi', {
            'fields': ('status', 'recipients_count', 'sent_count', 'failed_count', 'sent_at', 'created_at'),
            'classes': ('collapse',),
        }),
    )

    def status_badge(self, obj):
        colors = {
            'draft': '#6B7280',
            'sending': '#F59E0B',
            'sent': '#22C55E',
            'failed': '#EF4444',
        }
        color = colors.get(obj.status, '#6B7280')
        return format_html(
            '<span style="background:{};color:white;padding:2px 10px;'
            'border-radius:10px;font-size:11px;font-weight:600;">{}</span>',
            color, obj.get_status_display(),
        )
    status_badge.short_description = "Statut"

    @admin.action(description="📤 Envoyer la newsletter aux abonnés actifs")
    def action_send_campaign(self, request, queryset):
        """Envoi synchrone immédiat (pas de worker django-q2 en prod)."""
        from .models import EmailSubscriber
        from .tasks import send_newsletter_campaign_task

        subscriber_count = EmailSubscriber.objects.filter(is_active=True).count()
        if subscriber_count == 0:
            self.message_user(request, "❌ Aucun abonné actif.", level=messages.WARNING)
            return

        skipped = 0
        for campaign in queryset:
            if campaign.status != 'draft':
                skipped += 1
                continue

            try:
                result = send_newsletter_campaign_task(campaign_id=campaign.pk)
            except Exception as exc:
                self.message_user(
                    request,
                    f"❌ Erreur sur « {campaign.subject} » : {exc}",
                    level=messages.ERROR,
                )
                continue

            if result.get('error'):
                self.message_user(
                    request,
                    f"❌ « {campaign.subject} » : {result['error']}",
                    level=messages.ERROR,
                )
                continue

            total = result.get('total', 0)
            success = result.get('success', 0)
            failed = len(result.get('failed', []))

            self.message_user(
                request,
                f"📤 « {campaign.subject} » envoyée : {success}/{total} OK"
                f"{f', {failed} échec(s)' if failed else ''}.",
                level=messages.SUCCESS if success and not failed else messages.WARNING,
            )

        if skipped:
            self.message_user(
                request,
                f"⏭️ {skipped} campagne(s) ignorée(s) (déjà envoyée ou en cours).",
                level=messages.WARNING,
            )
