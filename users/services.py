"""User helpers (admin create — auto password + email). No API/serializers."""

from __future__ import annotations

import secrets
import string
import textwrap

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.mail import send_mail
from django.db.models import Q

from users.models import User

UTILISATEUR_GROUP = "Utilisateur"


def generate_password(length: int = 12) -> str:
    # Avoid ambiguous / hard-to-type chars (O/0, l/1, quotes, %, *…).
    alphabet = (
        "ABCDEFGHJKLMNPQRSTUVWXYZ"
        "abcdefghijkmnopqrstuvwxyz"
        "23456789"
        "!@#$?"
    )
    return "".join(secrets.choice(alphabet) for _ in range(length))


def ensure_utilisateur_group() -> Group:
    """
    Staff group for génie civil project work.
    - Full access to `projects` (+ presence in `accounts`)
    - Never includes `users` permissions (no user directory)
    """
    group, _ = Group.objects.get_or_create(name=UTILISATEUR_GROUP)
    perms = Permission.objects.filter(
        Q(content_type__app_label="projects")
        | Q(content_type__app_label="accounts")
    ).exclude(content_type__app_label="users")
    group.permissions.set(perms)
    return group


def apply_role_access(user: User) -> None:
    """
    Sync Django auth flags + group for product login.
    - Super Admin → is_superuser (users + projects + everything)
    - Utilisateur → is_staff + projects only (gestion de projets)
    """
    user.is_staff = True  # required for /admin/ login
    user.is_superuser = user.kind == User.UserKind.SUPER_ADMIN
    # Groups need a persisted pk — caller must save() first when creating.
    if not user.pk:
        return
    group = ensure_utilisateur_group()
    if user.kind == User.UserKind.USER:
        user.groups.add(group)
        # Hard strip any accidental user-admin perms.
        user.user_permissions.clear()
    else:
        user.groups.remove(group)


def send_account_credentials_email(
    user: User,
    password: str,
    *,
    reset: bool = False,
    login_url: str | None = None,
) -> None:
    """Send login credentials to the user's e-mail (Gmail / any inbox)."""
    company = getattr(settings, "COMPANY_NAME", "2os Gestion")
    login = (login_url or "").strip() or getattr(settings, "LOGIN_URL", "/admin/login/")
    to_email = (getattr(user, "email", "") or "").strip()
    if not to_email:
        raise ValueError("Impossible d'envoyer l'e-mail : adresse manquante.")
    if not password:
        raise ValueError("Impossible d'envoyer l'e-mail : mot de passe manquant.")

    if reset:
        subject = f"[{company}] Nouveau mot de passe"
        intro = (
            f"Un nouveau mot de passe a été généré pour votre compte {company}."
        )
        tip = "Pour des raisons de sécurité, changez-le après votre prochaine connexion."
    else:
        subject = f"[{company}] Vos identifiants de connexion"
        intro = (
            f"Votre compte {company} a été créé. "
            "Utilisez les identifiants ci-dessous pour vous connecter."
        )
        tip = "Pour des raisons de sécurité, changez le mot de passe après votre première connexion."

    message = textwrap.dedent(
        f"""\
        Bonjour {user.get_full_name() or to_email},

        {intro}

        E-mail (identifiant) : {to_email}
        Mot de passe         : {password}
        Connexion            : {login}

        {tip}

        Cordialement,
        {company}
        """
    )
    sent = send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        [to_email],
        fail_silently=False,
    )
    if not sent:
        raise RuntimeError(f"send_mail returned {sent} for {to_email}")


def reset_and_email_password(user: User, *, login_url: str | None = None) -> str:
    """Generate a new password, save it, e-mail credentials. Returns plaintext."""
    password = generate_password()
    user.set_password(password)
    user.save(update_fields=["password"])
    send_account_credentials_email(
        user, password, reset=True, login_url=login_url
    )
    return password


def _admin_notify_recipients() -> list[str]:
    """Same inbox as project alerts: PROJECT_NOTIFY_EMAILS (from EMAIL_HOST_USER)."""
    configured = getattr(settings, "PROJECT_NOTIFY_EMAILS", "") or ""
    if isinstance(configured, (list, tuple)):
        parts = [str(p).strip() for p in configured if str(p).strip()]
    else:
        parts = [p.strip() for p in str(configured).split(",") if p.strip()]
    return parts


def notify_user_updated(user: User, actor=None, changed_fields: list[str] | None = None) -> int:
    """Tell the admin (EMAIL_HOST_USER) that a user account was updated."""
    recipients = _admin_notify_recipients()
    if not recipients:
        return 0

    company = getattr(settings, "COMPANY_NAME", "2os Gestion")
    actor_name = "Système"
    if actor is not None:
        actor_name = (
            (getattr(actor, "get_full_name", lambda: "")() or "").strip()
            or getattr(actor, "email", "")
            or str(actor)
        )
    role = (
        user.get_kind_display()
        if hasattr(user, "get_kind_display")
        else getattr(user, "kind", "")
    )
    fields = ", ".join(changed_fields) if changed_fields else "—"
    subject = f"[{company}] Utilisateur modifié — {user.email}"
    message = textwrap.dedent(
        f"""\
        Bonjour,

        Un compte utilisateur a été modifié dans l'administration {company}.

        Action     : Modification
        E-mail     : {user.email}
        Nom        : {user.get_full_name() or "—"}
        Téléphone  : {getattr(user, "phone", "") or "—"}
        Rôle       : {role}
        Champs     : {fields}
        Auteur     : {actor_name}

        Cordialement,
        {company}
        """
    )
    return send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=True,
    )


def notify_user_created(new_user: User, actor=None) -> int:
    """
    Tell the admin (EMAIL_HOST_USER) that a user account was created.
    Separate from the credentials e-mail sent to the new user.
    """
    recipients = _admin_notify_recipients()
    if not recipients:
        return 0

    company = getattr(settings, "COMPANY_NAME", "2os Gestion")
    actor_name = "Système"
    if actor is not None:
        actor_name = (
            (getattr(actor, "get_full_name", lambda: "")() or "").strip()
            or getattr(actor, "email", "")
            or str(actor)
        )
    role = (
        new_user.get_kind_display()
        if hasattr(new_user, "get_kind_display")
        else getattr(new_user, "kind", "")
    )
    subject = f"[{company}] Utilisateur créé — {new_user.email}"
    message = textwrap.dedent(
        f"""\
        Bonjour,

        Un compte utilisateur a été créé dans l'administration {company}.

        Action     : Création
        E-mail     : {new_user.email}
        Nom        : {new_user.get_full_name() or "—"}
        Téléphone  : {getattr(new_user, "phone", "") or "—"}
        Rôle       : {role}
        Auteur     : {actor_name}

        Un mot de passe a été généré et envoyé à l'adresse du nouvel utilisateur.

        Cordialement,
        {company}
        """
    )
    return send_mail(
        subject,
        message,
        settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=True,
    )
