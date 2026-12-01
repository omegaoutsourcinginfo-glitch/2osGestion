from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone


class ActivityLog(models.Model):
    """Audit trail for boss/admin: who changed what (files, projects, …)."""

    class Action(models.TextChoices):
        CREATE = "CREATE", "Ajouté"
        UPDATE = "UPDATE", "Modifié"
        DELETE = "DELETE", "Supprimé"
        UPLOAD = "UPLOAD", "Fichier ajouté"
        REPLACE = "REPLACE", "Fichier remplacé"
        REMOVE_FILE = "REMOVE_FILE", "Fichier supprimé"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="activity_logs",
        verbose_name="Utilisateur",
    )
    action = models.CharField(
        max_length=20,
        choices=Action.choices,
        db_index=True,
        verbose_name="Action",
    )
    app_label = models.CharField(max_length=64, blank=True, default="")
    model_name = models.CharField(max_length=64, blank=True, default="", db_index=True)
    object_id = models.CharField(max_length=64, blank=True, default="")
    object_repr = models.CharField(max_length=255, blank=True, default="")
    project_code = models.CharField(max_length=16, blank=True, default="", db_index=True)
    summary = models.CharField(max_length=500, verbose_name="Résumé")
    details = models.TextField(blank=True, default="", verbose_name="Détails")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Activité"
        verbose_name_plural = "Activités"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        who = self.actor_id and str(self.actor) or "—"
        return f"{self.created_at:%Y-%m-%d %H:%M} · {who} · {self.summary}"


class UserPresence(models.Model):
    """Last activity of a site user (staff session)."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="presence",
        verbose_name="Utilisateur",
    )
    last_seen_at = models.DateTimeField(
        default=timezone.now,
        db_index=True,
        verbose_name="Dernière activité",
    )
    last_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
        verbose_name="Dernière IP",
    )

    class Meta:
        verbose_name = "Présence utilisateur"
        verbose_name_plural = "Présences utilisateurs"
        ordering = ["-last_seen_at"]

    def __str__(self) -> str:
        return f"{self.user.get_username()} — {self.last_seen_at:%Y-%m-%d %H:%M}"

    @property
    def is_online(self) -> bool:
        from accounts.services import ONLINE_WINDOW

        return self.last_seen_at >= timezone.now() - ONLINE_WINDOW
