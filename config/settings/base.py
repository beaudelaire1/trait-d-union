"""Base Django settings for Trait d'Union Studio website.

This file contains settings common to all environments. Environment-specific
settings (development, production) extend and override values defined here.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


# Base directory of the project
#
# ``__file__`` points to ``tus_website/config/settings/base.py``.  The
# directory structure is as follows:
#
# tus_website/
# ├── config/
# │   └── settings/
# │       └── base.py  ← this file
# ├── static/
# ├── templates/
# └── apps/
#
# We want ``BASE_DIR`` to resolve to the top‑level ``tus_website`` directory
# rather than the repository root.  Using ``parents[2]`` ascends
# from ``base.py`` → ``settings`` (0), ``config`` (1), ``tus_website`` (2).
BASE_DIR = Path(__file__).resolve().parents[2]

# Load environment variables from .env file (only in development, don't override existing)
load_dotenv(BASE_DIR / '.env', override=False)

# SECURITY WARNING: keep the secret key used in production secret!
_WEAK_KEYS = frozenset({
    'dev-local-only',
    'changez-moi',
    'changeme',
    'secret',
    'dev-secret-key-change-in-production',
    'build-only-placeholder',
    'your-secret-key-here',
    'django-insecure',
})

_secret = os.environ.get('DJANGO_SECRET_KEY', '').strip()
if not _secret or len(_secret) < 32 or _secret.lower() in _WEAK_KEYS:
    from django.core.management.utils import get_random_secret_key
    _secret = get_random_secret_key()
    import logging as _logging
    _logging.getLogger('django.security').warning(
        'DJANGO_SECRET_KEY absent ou trop faible (longueur=%d) — clé aléatoire générée '
        'automatiquement. Sessions invalidées à chaque redémarrage.',
        len(os.environ.get('DJANGO_SECRET_KEY', '')),
    )
else:
    import logging as _logging
    _logging.getLogger('django.security').info(
        'SECRET_KEY acceptée (longueur=%d, premiers chars=%s…)',
        len(_secret), _secret[:4],
    )
SECRET_KEY = _secret

# 🛡️ SECURITY: Anciennes clés acceptées pour valider les sessions existantes
# lors d'une rotation de SECRET_KEY (Django 4.1+). Les sessions signées avec
# une clé fallback restent valides en lecture, mais sont re-signées avec la
# nouvelle clé au prochain save (SESSION_SAVE_EVERY_REQUEST).
# En production, mettre l'ancienne clé dans DJANGO_SECRET_KEY_FALLBACK.
_fallback = os.environ.get('DJANGO_SECRET_KEY_FALLBACK', '').strip()
SECRET_KEY_FALLBACKS = [_fallback] if _fallback and len(_fallback) >= 32 else []

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = False

ALLOWED_HOSTS: list[str] = []

# Application definition
INSTALLED_APPS = [
    'jazzmin',  # Admin premium personnalisé
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',
    'django.contrib.sites',
    'django_htmx',
    'tinymce',
    # allauth
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    # local apps
    'apps.pages',
    'apps.portfolio',
    'apps.leads',
    'apps.resources',
    'apps.devis',
    'apps.factures',
    'apps.chroniques',
    'apps.clients',
    'apps.messaging',
    'apps.simulateur',
    'apps.audit',
    'apps.diagnostic',
    'apps.einvoicing',
    'services',
    'core',
    'django_q',
    # 🛡️ SECURITY: Admin 2FA (TOTP)
    'django_otp',
    'django_otp.plugins.otp_totp',
    'django_otp.plugins.otp_static',
]

# Django Sites framework
SITE_ID = 1

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    # 🔍 SEO: Canonical domain redirect (www → non-www, render → custom domain)
    # Placé APRÈS SessionMiddleware pour que Set-Cookie soit toujours émis,
    # même sur les réponses de redirection 301 (évite la perte de session).
    'config.middleware.CanonicalDomainMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # 🛡️ SECURITY: OTP verification middleware (2FA for admin)
    'django_otp.middleware.OTPMiddleware',
    # 🛡️ SECURITY: 2FA exigée sur toutes les routes sous l'URL admin
    'config.middleware_admin_otp.AdminOTPRequiredMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    # 🛡️ Session guard: loggue les anomalies de session admin (WARNING only, 0 overhead si OK)
    'config.middleware_session_debug.SessionGuardMiddleware',
    # HTMX must come before CommonMiddleware to set the proper flags
    'django_htmx.middleware.HtmxMiddleware',
    # allauth
    'allauth.account.middleware.AccountMiddleware',
    # 🛡️ SECURITY: CSP middleware (replaces custom SecurityHeadersMiddleware in production)
    'csp.middleware.CSPMiddleware',
    # 🛡️ SECURITY: Permissions-Policy header
    'django_permissions_policy.PermissionsPolicyMiddleware',
    # custom middlewares
    'config.middleware.RateLimitMiddleware',
    'config.middleware.CacheControlMiddleware',
    'config.middleware_force_password.ForcePasswordChangeMiddleware',
    # 🛡️ BANK-GRADE: Security event audit logging (login failures, rate limits, suspicious patterns)
    'config.middleware.SecurityAuditMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # The base template directory.  Because the Django project is
        # organised under ``tus_website/``, templates live in
        # ``tus_website/templates`` rather than the repository root.
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.captcha_settings',
                'core.context_processors.breadcrumbs',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
# https://docs.djangoproject.com/en/stable/ref/settings/#databases
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# ==============================================================================
# ⚡ CACHES — Explicit default (overridden in production.py with Redis)
# ==============================================================================
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'tus-default',
    }
}

# Password validation
# https://docs.djangoproject.com/en/stable/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        # 🛡️ BANK-GRADE: 12 chars minimum (ANSSI renforcé / PCI-DSS)
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 12},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

LANGUAGE_CODE = 'fr-fr'
TIME_ZONE = 'Europe/Paris'
USE_I18N = True
USE_L10N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files uploaded by users.  Ensure the ``media`` directory exists in
# the project root.  In development this folder is served by the
# ``django.views.static.serve`` view when ``DEBUG = True``.
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ==============================================================================
# 🛡️ SECURITY: File Upload Limits
# ==============================================================================
# Maximum size for uploaded files (10MB)
FILE_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB
# Maximum number of fields in POST request (anti-DoS)
DATA_UPLOAD_MAX_NUMBER_FIELDS = 1000

# ==============================================================================
# EMAIL CONFIGURATION
# ==============================================================================
# Brevo (ex-Sendinblue) API pour les emails transactionnels
BREVO_API_KEY = os.environ.get('BREVO_API_KEY', '')

# Si BREVO_API_KEY est défini, utiliser le backend API REST Brevo (pas de SMTP).
# Sinon, fallback console en dev.
if BREVO_API_KEY:
    EMAIL_BACKEND = 'core.services.brevo_backend.BrevoEmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# Configuration expéditeur
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'contact@traitdunion.studio')
# Une valeur saisie « Trait d\'Union » chez l'hébergeur arriverait avec sa barre oblique
DEFAULT_FROM_NAME = os.environ.get('DEFAULT_FROM_NAME', "Trait d'Union Studio").replace("\\'", "'")

# Email admin pour les notifications internes
ADMIN_EMAIL = os.environ.get('ADMIN_EMAIL', 'contact@traitdunion.studio')

# Email pour les notifications de tâches async et alertes critiques
# Si non défini, utilise ADMIN_EMAIL comme fallback
TASK_NOTIFICATION_EMAIL = os.environ.get('TASK_NOTIFICATION_EMAIL', os.environ.get('ADMIN_EMAIL', 'contact@traitdunion.studio'))

# ==============================================================================
# DJANGO-Q2 : Tâches asynchrones (emails, PDF, notifications)
# ==============================================================================
# Utilise la base de données comme broker (pas besoin de Redis).
# Lancer le worker avec : python manage.py qcluster
Q_CLUSTER = {
    'name': 'TUS',
    'workers': int(os.environ.get('Q_WORKERS', 2)),
    'recycle': 500,
    'timeout': 120,           # secondes max par tâche
    'retry': 180,             # retry si tâche échoue
    'compress': True,
    'save_limit': 250,        # garder les 250 derniers résultats
    'queue_limit': 500,
    'cpu_affinity': 1,
    'label': 'Tâches TUS',
    'orm': 'default',         # broker = base de données (ORM)
    'catch_up': False,        # ne pas rattraper les schedules ratés
    'ack_failures': True,
}

# reCAPTCHA v2 checkbox settings
# Obtenez vos clés sur https://www.google.com/recaptcha/admin
# Choisissez reCAPTCHA v2 "Je ne suis pas un robot" (checkbox)
RECAPTCHA_SITE_KEY = os.environ.get('RECAPTCHA_SITE_KEY', '')
RECAPTCHA_SECRET_KEY = os.environ.get('RECAPTCHA_SECRET_KEY', '')
TURNSTILE_SITE_KEY = os.environ.get('TURNSTILE_SITE_KEY', '')
TURNSTILE_SECRET_KEY = os.environ.get('TURNSTILE_SECRET_KEY', '')
try:
    TURNSTILE_FALLBACK_TIMEOUT_MS = int(os.environ.get('TURNSTILE_FALLBACK_TIMEOUT_MS', '2500') or 2500)
except (TypeError, ValueError):
    TURNSTILE_FALLBACK_TIMEOUT_MS = 2500

# ==============================================================================
# GOOGLE ANALYTICS 4
# ==============================================================================
GA4_MEASUREMENT_ID = os.environ.get('GA4_MEASUREMENT_ID', '')

# ==============================================================================
# PHASE 3 : STRIPE PAYMENT CONFIGURATION
# ==============================================================================
# Configuration Stripe pour les paiements en ligne
# Obtenez vos clés sur https://dashboard.stripe.com/apikeys
STRIPE_SECRET_KEY = os.environ.get('STRIPE_SECRET_KEY', '')
STRIPE_PUBLISHABLE_KEY = os.environ.get('STRIPE_PUBLISHABLE_KEY', '')
STRIPE_WEBHOOK_SECRET = os.environ.get('STRIPE_WEBHOOK_SECRET', '')

# Taux d'acompte par défaut (30%)
QUOTE_DEPOSIT_RATE = 0.30

# ==============================================================================
# CRM INTEGRATION (Airtable / HubSpot)
# ==============================================================================
AIRTABLE_API_KEY = os.environ.get('AIRTABLE_API_KEY', '')
AIRTABLE_BASE_ID = os.environ.get('AIRTABLE_BASE_ID', '')
AIRTABLE_TABLE_NAME = os.environ.get('AIRTABLE_TABLE_NAME', 'Leads')
HUBSPOT_API_KEY = os.environ.get('HUBSPOT_API_KEY', '')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'WARNING',
    },
}

# Branding pour les devis et factures
INVOICE_BRANDING = {
    'name': 'Trait d\'Union Studio',
    'tagline': "Quand l'élégance se conçoit, la performance se déploie",
    'address': '258 Av Justin Catayée Rte de la Madeleine',
    'city': 'Cayenne',
    'zip_code': '97300',
    'region': 'Guyane',
    'country': 'Guyane française',
    'phone': '+594 695 35 80 41',
    'email': 'contact@traitdunion.studio',
    'website': 'https://traitdunion.studio',
    'siret': '908 264 112 00016',
    'tva_intra': '',
    'iban': os.environ.get('INVOICE_IBAN', ''),
    'bic': os.environ.get('INVOICE_BIC', ''),
    'logo_url': '/static/img/tus-logo.svg',
}

QUOTE_BRANDING = INVOICE_BRANDING  # Alias pour les devis

# ==============================================================================
# AVIS GOOGLE BUSINESS — synchronisation automatique
# ==============================================================================
# Backend par défaut : Google Places API (New). Limite Google : 5 avis publics.
# La synchro alimente apps.pages.models.Testimonial (source='google').
# Voir apps/pages/services/google_reviews.py pour le détail.
GOOGLE_REVIEWS = {
    "API_KEY": os.environ.get("GOOGLE_PLACES_API_KEY", ""),
    "PLACE_ID": os.environ.get("GOOGLE_PLACE_ID", ""),
    "LANGUAGE": os.environ.get("GOOGLE_REVIEWS_LANGUAGE", "fr"),
}

# ==============================================================================
# AUDIT PORTFOLIO — PageSpeed Insights API
# ==============================================================================
# Clé optionnelle : sans clé, l'API publique fonctionne mais avec un quota
# fortement réduit (~25 req/jour). Avec clé : ~25 000 req/jour.
# Crée la clé dans Google Cloud Console (même projet que Places API),
# active "PageSpeed Insights API", restreins à l'IP du cron Render.
PAGESPEED_API_KEY = os.environ.get("PAGESPEED_API_KEY", "")

# ==============================================================================
# 🇫🇷 FACTURATION ÉLECTRONIQUE — Réforme 2026/2027
# ==============================================================================
# Bloc de configuration unique pour la conformité e-invoicing (EN 16931 / Factur-X).
# Voir .kiro/steering/einvoicing-fr.md pour le cadre réglementaire complet.
#
# Phases : Phase 1 = données + audit, Phase 2 = Factur-X, Phase 3 = PDP IOPOLE,
#          Phase 4 = API REST, Phase 5 = templates PDF mis à jour.
INVOICING = {
    # Régime fiscal de l'émetteur (TUS) — Guyane art. 294 CGI : TVA non applicable.
    # Override possible via env var EINVOICING_VAT_REGIME.
    # Valeurs : STANDARD | FRANCHISE | DOM_GUYANE_MAYOTTE | EXEMPT_OTHER.
    "VAT_REGIME": os.environ.get("EINVOICING_VAT_REGIME", "DOM_GUYANE_MAYOTTE"),
    # Format de sortie par défaut : FACTURX | UBL | CII
    "EINVOICE_FORMAT": os.environ.get("EINVOICING_FORMAT", "FACTURX"),
    # Profil Factur-X : MINIMUM | BASIC_WL | BASIC | EN16931 | EXTENDED
    "FACTURX_PROFILE": os.environ.get("EINVOICING_FACTURX_PROFILE", "EN16931"),
    # Émetteur (extrait de INVOICE_BRANDING + données réglementaires complémentaires)
    "EMITTER": {
        "name": INVOICE_BRANDING["name"],
        "legal_form": os.environ.get("EINVOICING_LEGAL_FORM", "AE"),  # auto-entrepreneur
        "siren": os.environ.get("EINVOICING_SIREN", "908264112"),
        "siret": INVOICE_BRANDING["siret"].replace(" ", ""),
        "vat_intra": INVOICE_BRANDING.get("tva_intra", "") or "",
        "ape_code": os.environ.get("EINVOICING_APE", ""),
        "address_line": INVOICE_BRANDING["address"],
        "city": INVOICE_BRANDING["city"],
        "zip_code": INVOICE_BRANDING["zip_code"],
        "country_code": os.environ.get("EINVOICING_COUNTRY", "FR"),
        "email": INVOICE_BRANDING["email"],
        "phone": INVOICE_BRANDING["phone"],
        "iban": INVOICE_BRANDING.get("iban", ""),
        "bic": INVOICE_BRANDING.get("bic", ""),
        "peppol_id": os.environ.get("EINVOICING_PEPPOL_ID", ""),  # ex. 0009:90826411200016
    },
    # PDP (Phase 3) — IOPOLE par défaut (Plateforme Agréée DGFiP), abstraction
    # permettant le swap (b2brouter, iopole, …).
    "PDP": {
        "PROVIDER": os.environ.get("EINVOICING_PDP_PROVIDER", "iopole"),
        "BASE_URL": os.environ.get("EINVOICING_PDP_BASE_URL", ""),
        "API_KEY": os.environ.get("EINVOICING_PDP_API_KEY", ""),
        "ACCOUNT_ID": os.environ.get("EINVOICING_PDP_ACCOUNT_ID", ""),
        "API_VERSION": os.environ.get("EINVOICING_PDP_API_VERSION", "2026-03-02"),
        "OAUTH_CLIENT_ID": os.environ.get("EINVOICING_PDP_OAUTH_CLIENT_ID", ""),
        "OAUTH_CLIENT_SECRET": os.environ.get("EINVOICING_PDP_OAUTH_CLIENT_SECRET", ""),
        "TOKEN_PATH": os.environ.get("EINVOICING_PDP_TOKEN_PATH", "/oauth/token"),
        "API_PREFIX": os.environ.get("EINVOICING_PDP_API_PREFIX", "/v1"),
        "WEBHOOK_SECRET": os.environ.get("EINVOICING_PDP_WEBHOOK_SECRET", ""),
        "TIMEOUT_SECONDS": int(os.environ.get("EINVOICING_PDP_TIMEOUT", "20")),
        "RETRY_MAX_ATTEMPTS": int(os.environ.get("EINVOICING_PDP_RETRIES", "5")),
        "SANDBOX": os.environ.get("EINVOICING_PDP_SANDBOX", "1") == "1",
    },
    # E-reporting B2C / cross-border (Phase 3) — TUS facture des particuliers via Stripe.
    "E_REPORTING_ENABLED": os.environ.get("EINVOICING_E_REPORTING", "1") == "1",
}


# Site URL (pour les emails) — garde-fou : jamais localhost en production
_raw_site_url = os.environ.get('SITE_URL', 'https://traitdunion.studio')
if any(h in _raw_site_url for h in ('localhost', '127.0.0.1', '0.0.0.0')):
    import logging as _logging
    _logging.getLogger(__name__).warning(
        "SITE_URL contient localhost (%r), fallback → https://traitdunion.studio", _raw_site_url
    )
    SITE_URL = 'https://traitdunion.studio'
else:
    SITE_URL = _raw_site_url.rstrip('/')

# ==============================================================================
# 🔻 ALPINE.JS — Bascule build CSP (retrait de 'unsafe-eval')
# ==============================================================================
# Les templates sont migrés au sous-ensemble CSP (Alpine.data + méthodes/getters).
# Activer le build @alpinejs/csp permet de retirer 'unsafe-eval' de la CSP.
# Bascule pilotée par variable d'environnement (zéro déploiement de code) :
#   ALPINE_CSP_BUILD=1   → charge @alpinejs/csp + retire 'unsafe-eval' (cf. production.py)
#   ALPINE_CSP_SRI=...   → hash d'intégrité SRI du build CSP (calculé après fetch) ; optionnel
# ⚠️ N'activer ALPINE_CSP_BUILD=1 qu'après QA navigateur (FAQ, simulateurs, portail).
ALPINE_VERSION = os.environ.get('ALPINE_VERSION', '3.14.8')
ALPINE_CSP_BUILD = os.environ.get('ALPINE_CSP_BUILD', '0') == '1'
ALPINE_CSP_SRI = os.environ.get('ALPINE_CSP_SRI', '').strip()
# Integrity du build STANDARD (connu, fixe) — utilisé tant que la bascule est off.
ALPINE_STD_SRI = 'sha384-X9kJyAubVxnP0hcA+AMMs21U445qsnqhnUF8EBlEpP3a42Kh/JwWjlv2ZcvGfphb'

# Jazzmin Admin Theme Configuration
JAZZMIN_SETTINGS = {
    # Branding
    "site_title": "TUS · Admin",
    "site_header": "TUS",
    "site_brand": "Trait d'Union",
    "site_logo": "img/tus-logo.svg",
    "login_logo": "img/tus-logo.svg",
    "site_logo_classes": "",
    "site_icon": "img/tus-icon.svg",
    "welcome_sign": "",
    "copyright": "Trait d'Union Studio · Guyane",
    "user_avatar": None,

    # Top menu — accès rapide
    "topmenu_links": [
        {"name": "Dashboard", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"name": "Leads", "url": "admin:leads_lead_changelist", "permissions": ["leads.view_lead"]},
        {"name": "Devis", "url": "admin:devis_quote_changelist", "permissions": ["devis.view_quote"]},
        {"name": "Factures", "url": "admin:factures_invoice_changelist", "permissions": ["factures.view_invoice"]},
        {"name": "↗ Site", "url": "/", "new_window": True},
    ],

    # Sidebar
    "show_sidebar": True,
    "navigation_expanded": False,
    "hide_apps": [],
    "hide_models": [],
    "order_with_respect_to": [
        "leads", "devis", "factures", "clients",
        "portfolio", "chroniques", "pages", "resources",
        "auth",
    ],

    # Icônes premium
    "icons": {
        "auth": "fas fa-shield-alt",
        "auth.user": "fas fa-user-astronaut",
        "auth.Group": "fas fa-layer-group",
        "leads.Lead": "fas fa-bolt",
        "leads.Client": "fas fa-handshake",
        "leads.EmailComposition": "fas fa-paper-plane",
        "portfolio.Project": "fas fa-gem",
        "portfolio.ProjectImage": "fas fa-camera-retro",
        "devis.Quote": "fas fa-file-signature",
        "devis.QuoteItem": "fas fa-stream",
        "factures.Invoice": "fas fa-file-invoice-dollar",
        "factures.InvoiceItem": "fas fa-receipt",
        "clients.ClientProfile": "fas fa-id-badge",
        "chroniques.Article": "fas fa-pen-nib",
        "chroniques.Category": "fas fa-tags",
        "pages.Page": "fas fa-pager",
        "pages.TrustedLogo": "fas fa-award",
        "resources.Resource": "fas fa-cubes",
        "services.Service": "fas fa-concierge-bell",
    },
    "default_icon_parents": "fas fa-chevron-right",
    "default_icon_children": "fas fa-angle-right",

    # UX
    "related_modal_active": True,
    "custom_css": "css/admin_custom.css",
    "custom_js": "js/admin_custom.js",
    "show_ui_builder": False,
    "changeform_format": "horizontal_tabs",
    "changeform_format_overrides": {
        "auth.user": "collapsible",
        "auth.group": "vertical_tabs",
    },
}

# Jazzmin UI Tweaks
JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False,
    "footer_small_text": True,
    "body_small_text": False,
    "brand_small_text": False,
    "brand_colour": "",
    "accent": "accent-primary",
    "navbar": "navbar-dark",
    "no_navbar_border": True,
    "navbar_fixed": True,
    "layout_boxed": False,
    "footer_fixed": False,
    "sidebar_fixed": True,
    "sidebar": "sidebar-dark-primary",
    "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False,
    "sidebar_nav_child_indent": True,
    "sidebar_nav_compact_style": True,
    "sidebar_nav_legacy_style": False,
    "sidebar_nav_flat_style": False,
    "theme": "darkly",
    "dark_mode_theme": None,
    "button_classes": {
        "primary": "btn-primary",
        "secondary": "btn-outline-light",
        "info": "btn-info",
        "warning": "btn-warning",
        "danger": "btn-danger",
        "success": "btn-success",
    },
    "actions_sticky_top": True,
}

# ============================================================================
# Django Allauth Configuration (Client Portal)
# ============================================================================
AUTHENTICATION_BACKENDS = [
    'django.contrib.auth.backends.ModelBackend',
    'allauth.account.auth_backends.AuthenticationBackend',
]

# Allauth settings
ACCOUNT_LOGIN_METHODS = {'email'}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']
ACCOUNT_ADAPTER = 'core.adapters.InvitationOnlyAccountAdapter'  # Pas d'inscription publique (accès sur invitation)
ACCOUNT_EMAIL_VERIFICATION = 'mandatory'  # 🛡️ SECURITY: force email verification before access
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_LOGOUT_ON_GET = False  # UX: prevent accidental logout via GET (bots, crawlers)
ACCOUNT_EMAIL_SUBJECT_PREFIX = ''  # Pas de préfixe [Site]
# Lien de confirmation email : 7 jours d'expiration, confirmation au clic (sans POST)
ACCOUNT_EMAIL_CONFIRMATION_EXPIRE_DAYS = 7
ACCOUNT_CONFIRM_EMAIL_ON_GET = True  # UX: un clic suffit pour confirmer
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True  # UX: connexion auto après confirmation
ACCOUNT_FORMS = {
    'login': 'core.forms.CaptchaLoginForm',
}
# 🛡️ BANK-GRADE: allauth brute-force protection (progressive lockout)
ACCOUNT_RATE_LIMITS = {
    'login_failed': '5/900s',  # max 5 tentatives, lockout 15 minutes (bank-grade)
}

# Redirections
LOGIN_REDIRECT_URL = '/ecosysteme-tus/'
ACCOUNT_LOGOUT_REDIRECT_URL = '/'

# ── TinyMCE ──────────────────────────────────────────────────────
TINYMCE_DEFAULT_CONFIG = {
    'theme': 'silver',
    'height': 480,
    'menubar': False,
    'plugins': 'lists link autolink table code charmap',
    'toolbar': (
        'undo redo | formatselect | bold italic underline | '
        'alignleft aligncenter alignright alignjustify | '
        'forecolor backcolor | bullist numlist | link table | removeformat | code'
    ),
    'block_formats': 'Paragraphe=p;Titre 2=h2;Titre 3=h3;Titre 4=h4;Citation=blockquote',
    'content_style': (
        "@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;700&display=swap');"
        "body { font-family: 'DM Sans', sans-serif; font-size: 16px; line-height: 1.7; "
        "color: #222; letter-spacing: -0.005em; }"
        "p { margin: 0 0 1rem; text-align: justify; }"
        "h2 { font-size: 1.4rem; margin: 1.5rem 0 0.8rem; }"
        "h3 { font-size: 1.2rem; margin: 1.2rem 0 0.6rem; }"
        "strong, b { font-weight: 700; }"
        "ul, ol { padding-left: 1.5em; margin: 0.8em 0; }"
        "li { margin-bottom: 0.3em; }"
        "blockquote { border-left: 3px solid #0B2DFF; padding: 0.5em 1em; margin: 1em 0; }"
    ),
    'branding': False,
    'statusbar': True,
    'valid_elements': (
        'p[style],br,strong/b,em/i,u,sub,sup,span[style],div[style],'
        'ul,ol,li,'
        'a[href|title|target],'
        'h2[style],h3[style],h4[style],h5[style],h6[style],'
        'blockquote[style],code,pre,hr,'
        'img[src|alt|title|width|height|loading|style],'
        'figure,figcaption,'
        'table,thead,tbody,tr,td[colspan|rowspan|style],th[colspan|rowspan|style]'
    ),
}
LOGIN_URL = '/accounts/login/'

# ==============================================================================
# 🛡️ SECURITY: Session hardening — 15 min inactivity timeout
# ==============================================================================
# Sliding window: chaque requête HTTP renouvelle le cookie pour 15 minutes.
# Si l'utilisateur ne fait AUCUNE requête pendant 15 min → session expirée.
# Un heartbeat JS dans l'admin maintient la session pendant l'utilisation active
# (édition de formulaires, lecture de pages).
SESSION_COOKIE_AGE = 900  # 15 minutes d'inactivité (sliding window)
SESSION_COOKIE_HTTPONLY = True  # Empêche l'accès JS au cookie de session
SESSION_COOKIE_SAMESITE = 'Lax'  # Protection CSRF cross-site
SESSION_COOKIE_PATH = '/'  # Cookie valide pour tout le site (explicite)
SESSION_SAVE_EVERY_REQUEST = True  # Renouvelle le TTL à chaque requête → inactivité only
SESSION_EXPIRE_AT_BROWSER_CLOSE = False  # Ne PAS expirer à la fermeture du navigateur
# 🛡️ BANK-GRADE: Custom cookie name to avoid Django fingerprinting
SESSION_COOKIE_NAME = 'tus_sid'
# 🛡️ BANK-GRADE: CSRF cookie hardening (avoid Django fingerprinting, HttpOnly)
CSRF_COOKIE_NAME = 'tus_ct'
# CSRF_COOKIE_HTTPONLY doit rester à False (défaut Django) pour que
# Jazzmin Admin et HTMX puissent lire le token CSRF via JavaScript.
CSRF_COOKIE_HTTPONLY = False

# 🛡️ SECURITY: Headers applied in ALL environments (dev + prod)
SECURE_CONTENT_TYPE_NOSNIFF = True  # X-Content-Type-Options: nosniff
X_FRAME_OPTIONS = 'DENY'  # Clickjacking protection
# 🛡️ SECURITY: Referrer policy (also set in production.py for HTTPS)
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# ==============================================================================
# 🛡️ SECURITY: Admin 2FA (TOTP) configuration
# ==============================================================================
OTP_TOTP_ISSUER = "Trait d'Union Studio Admin"