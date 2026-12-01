"""Record create/update/delete and file changes for project-related models."""

from __future__ import annotations

from django.db.models.signals import post_delete, post_save, pre_save

from accounts.activity import (
    changed_fields,
    file_field_names,
    filename_of,
    get_current_user,
    log_activity,
)
from accounts.models import ActivityLog

_SKIP_MODELS = {"activitylog", "userpresence", "logentry", "session"}
_connected = False


def connect_activity_signals() -> None:
    global _connected
    if _connected:
        return
    from django.apps import apps

    for model in apps.get_models():
        if model._meta.app_label != "projects":
            continue
        if model._meta.model_name in _SKIP_MODELS:
            continue
        label = model._meta.label
        pre_save.connect(_on_pre_save, sender=model, weak=False, dispatch_uid=f"act.pre.{label}")
        post_save.connect(_on_post_save, sender=model, weak=False, dispatch_uid=f"act.post.{label}")
        post_delete.connect(_on_post_delete, sender=model, weak=False, dispatch_uid=f"act.del.{label}")
    _connected = True


def _on_pre_save(sender, instance, **kwargs):
    if not instance.pk:
        instance._activity_old = None
        return
    try:
        instance._activity_old = sender.objects.filter(pk=instance.pk).first()
    except Exception:
        instance._activity_old = None


def _on_post_save(sender, instance, created, **kwargs):
    if get_current_user() is None:
        return

    label = sender._meta.verbose_name
    files = file_field_names(sender)
    old = getattr(instance, "_activity_old", None)

    if created:
        file_notes = []
        for name in files:
            fname = filename_of(getattr(instance, name, None))
            if fname:
                file_notes.append(fname)
        if file_notes:
            log_activity(
                action=ActivityLog.Action.UPLOAD,
                instance=instance,
                summary=f"Ajouté {label} avec fichier",
                details=", ".join(file_notes),
            )
        else:
            log_activity(
                action=ActivityLog.Action.CREATE,
                instance=instance,
                summary=f"Ajouté {label}",
                details=str(instance),
            )
        return

    if old is None:
        return

    for name in files:
        field = sender._meta.get_field(name)
        old_name = filename_of(getattr(old, name, None))
        new_name = filename_of(getattr(instance, name, None))
        if old_name != new_name:
            if old_name and not new_name:
                log_activity(
                    action=ActivityLog.Action.REMOVE_FILE,
                    instance=instance,
                    summary=f"Fichier supprimé ({field.verbose_name})",
                    details=old_name,
                )
            elif not old_name and new_name:
                log_activity(
                    action=ActivityLog.Action.UPLOAD,
                    instance=instance,
                    summary=f"Fichier ajouté ({field.verbose_name})",
                    details=new_name,
                )
            else:
                log_activity(
                    action=ActivityLog.Action.REPLACE,
                    instance=instance,
                    summary=f"Fichier remplacé ({field.verbose_name})",
                    details=f"{old_name} → {new_name}",
                )

    diffs = changed_fields(old, instance, skip={"updated_at", "created_at", *files})
    if diffs:
        log_activity(
            action=ActivityLog.Action.UPDATE,
            instance=instance,
            summary=f"Modifié {label}",
            details=", ".join(diffs),
        )


def _on_post_delete(sender, instance, **kwargs):
    if get_current_user() is None:
        return
    label = sender._meta.verbose_name
    files = file_field_names(sender)
    file_notes = [filename_of(getattr(instance, n, None)) for n in files]
    file_notes = [f for f in file_notes if f]
    details = ", ".join(file_notes) if file_notes else str(instance)
    log_activity(
        action=ActivityLog.Action.DELETE,
        instance=instance,
        summary=f"Supprimé {label}",
        details=details,
        object_repr=str(instance),
        project_code=str(
            getattr(getattr(instance, "project", None), "code", "")
            or getattr(instance, "code", "")
            or ""
        ),
    )
