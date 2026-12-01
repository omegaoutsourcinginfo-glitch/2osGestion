"""Project helpers — admin notifications (no API/serializers)."""

from __future__ import annotations

import logging
import textwrap

from django.conf import settings
from django.core.mail import send_mail
from django.contrib.auth import get_user_model

logger = logging.getLogger(__name__)

User = get_user_model()

# Human labels for common Project fields in notification emails.
_FIELD_LABELS = {
    "titre": "Titre du projet",
    "statut_actuel": "Statut actuel du projet",
    "prefecture": "Préfecture / Province",
    "commune": "Commune",
    "situation_localisation": "Situation & Localisation",
    "voie_acces": "Accès au site",
    "consistance_globale": "Consistance du projet",
    "nombre_lots": "Nombre de lots / Unités",
    "emprise_servitudes": "Servitudes d'urbanisme",
    "is_archived": "Archivé",
}


def project_notify_recipients(*, exclude_user=None) -> list[str]:
    """
    Who receives create/edit project alerts.

    Priority:
    1. settings.PROJECT_NOTIFY_EMAILS (defaults to EMAIL_HOST_USER)
    2. active superusers with an e-mail
    """
    configured = getattr(settings, "PROJECT_NOTIFY_EMAILS", "") or ""
    if configured:
        raw = configured if isinstance(configured, (list, tuple)) else str(configured)
        if isinstance(raw, str):
            parts = [p.strip() for p in raw.split(",") if p.strip()]
        else:
            parts = [str(p).strip() for p in raw if str(p).strip()]
        if parts:
            return parts

    qs = User.objects.filter(
        is_active=True, is_superuser=True
    ).exclude(email="")
    if exclude_user is not None and getattr(exclude_user, "pk", None):
        qs = qs.exclude(pk=exclude_user.pk)
    emails = []
    seen = set()
    for email in qs.values_list("email", flat=True):
        key = (email or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            emails.append(email.strip())
    return emails


def _actor_label(actor) -> str:
    if actor is None:
        return "Système"
    name = ""
    if hasattr(actor, "get_full_name"):
        name = (actor.get_full_name() or "").strip()
    email = getattr(actor, "email", "") or ""
    if name and email:
        return f"{name} <{email}>"
    return name or email or str(actor)


def _format_changed_fields(changed_fields: list[str] | None) -> str:
    if not changed_fields:
        return "— (détails non listés)"
    lines = []
    for name in changed_fields:
        if name in ("created_by", "updated_by", "created_at", "updated_at", "code"):
            continue
        label = _FIELD_LABELS.get(name, name)
        lines.append(f"  • {label}")
    return "\n".join(lines) if lines else "— (métadonnées uniquement)"


def notify_project_saved(
    project,
    actor,
    *,
    created: bool,
    changed_fields: list[str] | None = None,
) -> int:
    """
    E-mail staff about a project create/edit in admin.

    Returns number of messages sent (0 if no recipients / empty mailer).
    """
    recipients = project_notify_recipients()
    if not recipients:
        logger.info("notify_project_saved: no staff recipients — skipped")
        return 0

    company = getattr(settings, "COMPANY_NAME", "2os Gestion")
    actor_txt = _actor_label(actor)
    code = getattr(project, "code", "") or "—"
    titre = getattr(project, "titre", "") or "—"
    statut = ""
    if hasattr(project, "get_statut_actuel_display"):
        statut = project.get_statut_actuel_display()
    else:
        statut = getattr(project, "statut_actuel", "") or "—"

    if created:
        subject = f"[{company}] Projet créé — {code}"
        action = "créé"
        details = textwrap.dedent(
            f"""\
            Action     : Création
            Projet     : {code} — {titre}
            Statut     : {statut}
            Auteur     : {actor_txt}
            """
        )
    else:
        subject = f"[{company}] Projet modifié — {code}"
        action = "modifié"
        details = textwrap.dedent(
            f"""\
            Action     : Modification
            Projet     : {code} — {titre}
            Statut     : {statut}
            Auteur     : {actor_txt}
            Champs     :
            {_format_changed_fields(changed_fields)}
            """
        )

    body = textwrap.dedent(
        f"""\
        Bonjour,

        Un projet a été {action} dans l'administration {company}.

        {details}
        Cordialement,
        {company}
        """
    )

    sent = send_mail(
        subject,
        body,
        settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=True,
    )
    if not sent:
        logger.warning(
            "notify_project_saved: send_mail returned %s for project %s",
            sent,
            code,
        )
    return sent


def notify_admin_record_saved(
    obj,
    actor,
    *,
    created: bool,
    label: str | None = None,
) -> int:
    """
    E-mail the admin (EMAIL_HOST_USER / PROJECT_NOTIFY_EMAILS) about any
    create/update in the admin (planning, financement, dossiers, …).
    """
    recipients = project_notify_recipients()
    if not recipients:
        logger.info("notify_admin_record_saved: no recipients — skipped")
        return 0

    company = getattr(settings, "COMPANY_NAME", "2os Gestion")
    actor_txt = _actor_label(actor)
    meta = obj._meta
    kind = (label or meta.verbose_name or meta.model_name or "Enregistrement").strip()
    kind = kind[:1].upper() + kind[1:] if kind else "Enregistrement"

    project = getattr(obj, "project", None)
    if project is not None:
        code = getattr(project, "code", "") or "—"
        titre = getattr(project, "titre", "") or "—"
        ref = f"{code} — {titre}"
    else:
        ref = str(obj)

    action = "créé" if created else "modifié"
    subject = f"[{company}] {kind} {action} — {ref}"
    body = textwrap.dedent(
        f"""\
        Bonjour,

        Un enregistrement a été {action} dans l'administration {company}.

        Type       : {kind}
        Action     : {"Création" if created else "Modification"}
        Référence  : {ref}
        Auteur     : {actor_txt}

        Cordialement,
        {company}
        """
    )
    sent = send_mail(
        subject,
        body,
        settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=True,
    )
    if not sent:
        logger.warning(
            "notify_admin_record_saved: send_mail returned %s for %s",
            sent,
            ref,
        )
    return sent
