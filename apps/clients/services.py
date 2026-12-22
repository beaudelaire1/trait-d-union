"""
Services de gestion des comptes clients — Écosystème TUS.

Fonctions utilitaires pour créer, provisionner et gérer les comptes
d'accès au portail client, indépendamment d'un devis.
"""
import secrets
import logging
from dataclasses import dataclass
from typing import Optional

from django.contrib.auth.models import User
from django.db import transaction
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from core.services.email_rendering import html_to_text, site_base_url

from .models import ClientProfile

logger = logging.getLogger(__name__)


class ClientAccountError(Exception):
    """Erreur lors de la création d'un compte client."""
    pass


@dataclass
class ClientAccountResult:
    """Résultat de la création d'un compte client."""
    user: User
    client_profile: ClientProfile
    is_new: bool
    temporary_password: Optional[str] = None


def create_client_account(
    email: str,
    full_name: str = '',
    company_name: str = '',
    phone: str = '',
    address: str = '',
    *,
    send_email: bool = True,
) -> ClientAccountResult:
    """Crée un compte client (User + ClientProfile) avec mot de passe temporaire.

    Utilisable depuis :
    - L'admin devis (action sur contacts)
    - L'admin clients (création manuelle)
    - La validation de devis (use case existant)
    - Tout autre point d'entrée

    Si le User existe déjà (même email), on récupère le compte existant
    sans recréer ni renvoyer de mot de passe.

    Args:
        email: Email du client (obligatoire)
        full_name: Nom complet du client
        company_name: Nom de la société
        phone: Numéro de téléphone
        address: Adresse postale
        send_email: Envoyer l'email de bienvenue (défaut: True)

    Returns:
        ClientAccountResult avec le User, ClientProfile, et mot de passe temporaire

    Raises:
        ClientAccountError si email invalide ou erreur critique
    """
    if not email or not email.strip():
        raise ClientAccountError("L'email est obligatoire pour créer un compte client.")

    email = email.strip().lower()
    is_new = False
    temporary_password = None

    with transaction.atomic():
        try:
            user = User.objects.get(email__iexact=email)
            logger.info(f"Compte client existant : {email}")
        except User.DoesNotExist:
            is_new = True
            temporary_password = secrets.token_urlsafe(24)  # 🛡️ BANK-GRADE: 192-bit entropy

            # Username à partir de l'email
            username_base = email.split('@')[0]
            username = username_base
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f"{username_base}{counter}"
                counter += 1

            # Extraire prénom/nom
            first_name = ''
            last_name = ''
            if full_name:
                parts = full_name.strip().split(' ', 1)
                first_name = parts[0][:30]
                last_name = parts[1][:30] if len(parts) > 1 else ''

            user = User.objects.create_user(
                username=username,
                email=email,
                password=temporary_password,
                first_name=first_name,
                last_name=last_name,
            )
            logger.info(f"Compte client créé : {username} ({email})")

            # Allauth : marquer l'email comme vérifié (compte créé sur invitation admin)
            # Sans cela, ACCOUNT_EMAIL_VERIFICATION='mandatory' bloquerait la connexion.
            # IMPORTANT : update_or_create (pas get_or_create) car allauth peut
            # créer automatiquement un EmailAddress(verified=False) via ses signaux
            # AVANT que ce code ne s'exécute. get_or_create n'applique 'defaults'
            # que lors de la création → le verified=False ne serait jamais corrigé.
            try:
                from allauth.account.models import EmailAddress
                EmailAddress.objects.update_or_create(
                    user=user,
                    email=email,
                    defaults={'verified': True, 'primary': True},
                )
            except Exception as exc:
                logger.warning(f"Impossible de créer/mettre à jour EmailAddress allauth : {exc}")

        # Créer / récupérer le ClientProfile
        client_profile, profile_created = ClientProfile.objects.get_or_create(
            user=user,
            defaults={
                'full_name': full_name or '',
                'email': email,
                'company_name': company_name or '',
                'phone': phone or '',
                'address': address or '',
                'must_change_password': is_new,
            }
        )

        if is_new:
            client_profile.must_change_password = True
            client_profile.save(update_fields=['must_change_password'])

    # Envoyer l'email de bienvenue en arrière-plan
    if is_new and send_email and temporary_password:
        try:
            from core.tasks import async_send_welcome_email
            async_send_welcome_email(user.pk, temporary_password)
        except Exception as e:
            logger.exception(f"Échec dispatch email bienvenue : {e}")

    return ClientAccountResult(
        user=user,
        client_profile=client_profile,
        is_new=is_new,
        temporary_password=temporary_password if is_new else None,
    )


def send_welcome_email(
    user: User,
    temporary_password: str,
    *,
    context_label: str = '',
    is_reset: bool = False,
) -> None:
    """Envoie au client ses identifiants d'accès à l'espace client.

    Args:
        user: L'utilisateur Django créé
        temporary_password: Le mot de passe temporaire généré
        context_label: Libellé optionnel (ex: "Devis DEV-2026-042")
        is_reset: Le compte existait déjà, seul le mot de passe est nouveau
    """
    login_url = f"{site_base_url()}/accounts/login/"
    first_name = user.first_name or user.username
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'contact@traitdunion.studio')

    if is_reset:
        subject = "Votre nouveau mot de passe temporaire — Trait d'Union Studio"
    else:
        subject = "Bienvenue chez Trait d'Union Studio — accès portail client"

    html_content = render_to_string('emails/welcome.html', {
        'first_name': user.first_name,
        'email': user.email,
        'temporary_password': temporary_password,
        'login_url': login_url,
        'context_label': context_label,
        'is_reset': is_reset,
    })
    text_content = html_to_text(html_content)

    # Envoi : priorité API Brevo, fallback Django SMTP/console
    try:
        from core.services.email_backends import brevo_service
        if brevo_service.is_configured():
            brevo_service.send_email(
                to_email=user.email,
                to_name=first_name,
                subject=subject,
                html_content=html_content,
                from_email=from_email,
                from_name=getattr(settings, 'DEFAULT_FROM_NAME', "Trait d'Union Studio"),
                tags=['welcome', 'client', 'portal'],
            )
            logger.info(f"Email bienvenue envoyé via Brevo à {user.email}")
            return
    except Exception as exc:
        logger.warning(f"Brevo indisponible, fallback Django: {exc}")

    msg = EmailMultiAlternatives(subject, text_content, from_email, [user.email])
    msg.attach_alternative(html_content, "text/html")
    msg.send(fail_silently=False)


def reset_password_and_notify(user: User) -> str:
    """Réinitialise le mot de passe d'un client et envoie un nouvel email.

    Utile pour :
    - Renvoyer les identifiants à un client
    - Réinitialiser un mot de passe oublié depuis l'admin

    Returns:
        Le nouveau mot de passe temporaire
    """
    new_password = secrets.token_urlsafe(24)  # 🛡️ BANK-GRADE: 192-bit entropy
    user.set_password(new_password)
    user.save(update_fields=['password'])

    # Activer le flag must_change_password
    try:
        profile = user.client_profile
        profile.must_change_password = True
        profile.save(update_fields=['must_change_password'])
    except ClientProfile.DoesNotExist:
        pass

    send_welcome_email(user, new_password, is_reset=True)
    return new_password


def send_password_changed_email(user: User) -> None:
    """Envoie un email de confirmation après changement de mot de passe.

    Informe le client que son mot de passe a bien été modifié.
    Inclut un appel à l'action si ce n'est pas lui.
    """
    first_name = user.first_name or user.username
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'contact@traitdunion.studio')
    subject = "Mot de passe modifié — Trait d'Union Studio"

    html_content = render_to_string('emails/password_changed.html', {
        'first_name': user.first_name,
        'portal_url': f"{site_base_url()}/ecosysteme-tus/",
    })
    text_content = html_to_text(html_content)

    try:
        from core.services.email_backends import brevo_service
        if brevo_service.is_configured():
            brevo_service.send_email(
                to_email=user.email,
                to_name=first_name,
                subject=subject,
                html_content=html_content,
                from_email=from_email,
                from_name=getattr(settings, 'DEFAULT_FROM_NAME', "Trait d'Union Studio"),
                tags=['password_changed', 'security', 'portal'],
            )
            logger.info(f"Email confirmation changement mdp envoyé via Brevo à {user.email}")
            return
    except Exception as exc:
        logger.warning(f"Brevo indisponible, fallback Django: {exc}")

    msg = EmailMultiAlternatives(subject, text_content, from_email, [user.email])
    msg.attach_alternative(html_content, "text/html")
    msg.send(fail_silently=False)


# ==============================================================================
# NOTIFICATION ADMIN : NOUVEAU COMMENTAIRE CLIENT
# ==============================================================================

def send_new_comment_notification_to_admin(comment) -> None:
    """Envoie un email à l'admin quand un client poste un commentaire sur un projet.

    Args:
        comment: instance de ProjectComment (avec project et author chargés)
    """
    admin_email = getattr(settings, 'ADMIN_EMAIL', 'contact@traitdunion.studio')
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'contact@traitdunion.studio')
    author_name = comment.author.get_full_name() or comment.author.username
    project_name = comment.project.name

    subject = f"Nouveau message client — {project_name}"

    details = [
        {'label': 'De', 'value': f'{author_name} ({comment.author.email})'},
        {'label': 'Projet', 'value': project_name},
    ]
    if comment.attachment:
        details.append({'label': 'Pièce jointe', 'value': 'Oui, à consulter dans le projet'})

    html_content = render_to_string('emails/notification_generic.html', {
        'headline': 'Nouveau message client',
        'preheader': comment.message,
        'details': details,
        'quote_label': 'Message',
        'quote': comment.message,
        'cta_url': (
            f"{site_base_url()}/tus-gestion-secure/clients/project/{comment.project.pk}/change/"
        ),
        'cta_text': "Voir le projet dans l'admin",
    })
    text_content = html_to_text(html_content)

    try:
        from core.services.email_backends import brevo_service
        if brevo_service.is_configured():
            brevo_service.send_email(
                to_email=admin_email,
                to_name="Trait d'Union Studio",
                subject=subject,
                html_content=html_content,
                from_email=from_email,
                from_name=getattr(settings, 'DEFAULT_FROM_NAME', "Trait d'Union Studio"),
                tags=['client_comment', 'notification', 'admin'],
            )
            logger.info(f"Notification nouveau commentaire envoyée via Brevo à {admin_email}")
            return
    except Exception as exc:
        logger.warning(f"Brevo indisponible, fallback Django: {exc}")

    msg = EmailMultiAlternatives(subject, text_content, from_email, [admin_email])
    msg.attach_alternative(html_content, "text/html")
    msg.send(fail_silently=False)
