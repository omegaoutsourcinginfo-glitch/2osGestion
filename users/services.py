"""User helpers (admin create — auto password + email). No API/serializers."""

from __future__ import annotations

import secrets

from django.contrib.auth.models import Group, Permission
from django.db.models import Q

from core.mail import absolute_url, company_name, send_branded_mail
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
    # Utilisateur may manage projects, but only Super Admin can delete a project.
    perms = (
        Permission.objects.filter(
            Q(content_type__app_label="projects")
            | Q(content_type__app_label="accounts")
        )
        .exclude(content_type__app_label="users")
        .exclude(codename="delete_project")
    )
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
    company = company_name()
    login = absolute_url(
        (login_url or "").strip() or "/admin/login/"
    )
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
        tip = (
            "Pour des raisons de sécurité, changez-le après votre prochaine connexion."
        )
    else:
        subject = f"[{company}] Vos identifiants de connexion"
        intro = (
            f"Votre compte {company} a été créé. "
            "Utilisez les identifiants ci-dessous pour vous connecter."
        )
        tip = (
            "Pour des raisons de sécurité, changez le mot de passe "
            "après votre première connexion."
        )

    sent = send_branded_mail(
        subject=subject,
        to=[to_email],
        template_name="credentials",
        context={
            "greeting": user.get_full_name() or to_email,
            "intro": intro,
            "tip": tip,
            "reset": reset,
            "login_url": login,
            "rows": [
                {"label": "E-mail", "value": to_email},
                {"label": "Mot de passe", "value": password},
            ],
        },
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
    from django.conf import settings

    configured = getattr(settings, "PROJECT_NOTIFY_EMAILS", "") or ""
    if isinstance(configured, (list, tuple)):
        parts = [str(p).strip() for p in configured if str(p).strip()]
    else:
        parts = [p.strip() for p in str(configured).split(",") if p.strip()]
    return parts


def _actor_name(actor) -> str:
    if actor is None:
        return "Système"
    return (
        (getattr(actor, "get_full_name", lambda: "")() or "").strip()
        or getattr(actor, "email", "")
        or str(actor)
    )


def notify_user_updated(user: User, actor=None, changed_fields: list[str] | None = None) -> int:
    """Tell the admin (EMAIL_HOST_USER) that a user account was updated."""
    recipients = _admin_notify_recipients()
    if not recipients:
        return 0

    company = company_name()
    role = (
        user.get_kind_display()
        if hasattr(user, "get_kind_display")
        else getattr(user, "kind", "")
    )
    fields = ", ".join(changed_fields) if changed_fields else "—"
    subject = f"[{company}] Utilisateur modifié — {user.email}"
    return send_branded_mail(
        subject=subject,
        to=recipients,
        template_name="admin_alert",
        context={
            "title": "Compte utilisateur modifié",
            "intro": (
                f"Un compte utilisateur a été modifié dans l'administration {company}."
            ),
            "rows": [
                {"label": "Action", "value": "Modification"},
                {"label": "E-mail", "value": user.email},
                {"label": "Nom", "value": user.get_full_name() or "—"},
                {"label": "Téléphone", "value": getattr(user, "phone", "") or "—"},
                {"label": "Rôle", "value": role or "—"},
                {"label": "Champs", "value": fields},
                {"label": "Auteur", "value": _actor_name(actor)},
            ],
        },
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

    company = company_name()
    role = (
        new_user.get_kind_display()
        if hasattr(new_user, "get_kind_display")
        else getattr(new_user, "kind", "")
    )
    subject = f"[{company}] Utilisateur créé — {new_user.email}"
    return send_branded_mail(
        subject=subject,
        to=recipients,
        template_name="admin_alert",
        context={
            "title": "Compte utilisateur créé",
            "intro": (
                f"Un compte utilisateur a été créé dans l'administration {company}."
            ),
            "note": (
                "Un mot de passe a été généré et envoyé à l'adresse "
                "du nouvel utilisateur."
            ),
            "rows": [
                {"label": "Action", "value": "Création"},
                {"label": "E-mail", "value": new_user.email},
                {"label": "Nom", "value": new_user.get_full_name() or "—"},
                {"label": "Téléphone", "value": getattr(new_user, "phone", "") or "—"},
                {"label": "Rôle", "value": role or "—"},
                {"label": "Auteur", "value": _actor_name(actor)},
            ],
        },
        fail_silently=True,
    )
