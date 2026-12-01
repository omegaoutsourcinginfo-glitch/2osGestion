"""Thread-local current user + activity logging helpers."""

from __future__ import annotations

import threading
from typing import Any

from django.contrib.auth import get_user_model
from django.db import models

_local = threading.local()


def set_current_user(user) -> None:
    _local.user = user if getattr(user, "is_authenticated", False) else None


def clear_current_user() -> None:
    _local.user = None


def get_current_user():
    return getattr(_local, "user", None)


def log_activity(
    *,
    action: str,
    instance: models.Model | None = None,
    summary: str,
    details: str = "",
    actor=None,
    project_code: str = "",
    object_repr: str = "",
) -> None:
    from accounts.models import ActivityLog

    user = actor if actor is not None else get_current_user()
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None

    model = instance.__class__ if instance is not None else None
    ActivityLog.objects.create(
        actor=user if isinstance(user, get_user_model()) else None,
        action=action,
        app_label=(model._meta.app_label if model else ""),
        model_name=(model._meta.model_name if model else ""),
        object_id=str(getattr(instance, "pk", "") or ""),
        object_repr=(object_repr or (str(instance) if instance is not None else ""))[:255],
        project_code=(project_code or _project_code_from(instance))[:16],
        summary=summary[:500],
        details=(details or "")[:2000],
    )


def _project_code_from(instance: models.Model | None) -> str:
    if instance is None:
        return ""
    code = getattr(instance, "code", None)
    if code:
        return str(code)
    project = getattr(instance, "project", None)
    if project is not None:
        return str(getattr(project, "code", "") or "")
    return ""


def file_field_names(model: type[models.Model]) -> list[str]:
    names: list[str] = []
    for field in model._meta.get_fields():
        if isinstance(field, (models.FileField, models.ImageField)):
            names.append(field.name)
    return names


def changed_fields(old: models.Model, new: models.Model, *, skip: set[str] | None = None) -> list[str]:
    skip = skip or {"updated_at", "created_at"}
    changed: list[str] = []
    for field in new._meta.concrete_fields:
        name = field.name
        if name in skip or name == "id":
            continue
        if getattr(old, name, None) != getattr(new, name, None):
            changed.append(field.verbose_name or name)
    return changed


def filename_of(value: Any) -> str:
    if not value:
        return ""
    name = getattr(value, "name", None) or str(value)
    return name.rsplit("/", 1)[-1]
