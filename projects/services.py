"""Project helpers — admin notifications (no API/serializers)."""

from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse

from core.mail import absolute_url, company_name, send_branded_mail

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
    labels = []
    for name in changed_fields:
        if name in ("created_by", "updated_by", "created_at", "updated_at", "code"):
            continue
        labels.append(_FIELD_LABELS.get(name, name))
    if not labels:
        return "— (métadonnées uniquement)"
    return " · ".join(labels)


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

    company = company_name()
    actor_txt = _actor_label(actor)
    code = getattr(project, "code", "") or "—"
    titre = getattr(project, "titre", "") or "—"
    if hasattr(project, "get_statut_actuel_display"):
        statut = project.get_statut_actuel_display()
    else:
        statut = getattr(project, "statut_actuel", "") or "—"

    if created:
        subject = f"[{company}] Projet créé — {code}"
        title = "Nouveau projet créé"
        action = "Création"
        intro = f"Un projet a été créé dans l'administration {company}."
        rows = [
            {"label": "Action", "value": action},
            {"label": "Projet", "value": f"{code} — {titre}"},
            {"label": "Statut", "value": statut},
            {"label": "Auteur", "value": actor_txt},
        ]
    else:
        subject = f"[{company}] Projet modifié — {code}"
        title = "Projet modifié"
        action = "Modification"
        intro = f"Un projet a été modifié dans l'administration {company}."
        rows = [
            {"label": "Action", "value": action},
            {"label": "Projet", "value": f"{code} — {titre}"},
            {"label": "Statut", "value": statut},
            {"label": "Auteur", "value": actor_txt},
            {"label": "Champs", "value": _format_changed_fields(changed_fields)},
        ]

    action_url = ""
    try:
        if getattr(project, "pk", None):
            action_url = absolute_url(
                reverse("admin:projects_project_change", args=[project.pk])
            )
    except Exception:  # noqa: BLE001
        action_url = ""

    sent = send_branded_mail(
        subject=subject,
        to=recipients,
        template_name="admin_alert",
        context={
            "title": title,
            "intro": intro,
            "rows": rows,
            "action_url": action_url,
            "action_label": "Ouvrir le projet" if action_url else "",
        },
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

    company = company_name()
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
    sent = send_branded_mail(
        subject=subject,
        to=recipients,
        template_name="admin_alert",
        context={
            "title": f"{kind} {action}",
            "intro": (
                f"Un enregistrement a été {action} dans l'administration {company}."
            ),
            "rows": [
                {"label": "Type", "value": kind},
                {"label": "Action", "value": "Création" if created else "Modification"},
                {"label": "Référence", "value": ref},
                {"label": "Auteur", "value": actor_txt},
            ],
        },
        fail_silently=True,
    )
    if not sent:
        logger.warning(
            "notify_admin_record_saved: send_mail returned %s for %s",
            sent,
            ref,
        )
    return sent
