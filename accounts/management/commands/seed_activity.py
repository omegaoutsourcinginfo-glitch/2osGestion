"""Seed realistic ActivityLog rows tied to real users/projects/files."""

from __future__ import annotations

import random
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import ActivityLog
from projects.models import Project


def _basename(field) -> str:
    if not field:
        return ""
    name = getattr(field, "name", "") or str(field)
    return Path(name).name


class Command(BaseCommand):
    help = (
        "Génère des activités réalistes (création, fichiers, modifications) "
        "liées aux vrais utilisateurs et projets."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Vide ActivityLog avant de reseeder.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        users = list(User.objects.filter(is_active=True))
        if not users:
            self.stderr.write("Aucun utilisateur actif.")
            return

        projects = list(
            Project.objects.select_related("created_by", "updated_by").prefetch_related(
                "documents", "images"
            )
        )
        if not projects:
            self.stderr.write("Aucun projet. Lancez d'abord: manage.py seed_demo_projects")
            return

        if options["clear"]:
            deleted, _ = ActivityLog.objects.all().delete()
            self.stdout.write(f"Activités supprimées: {deleted}")

        assigned = self._assign_authors(projects, users)
        self.stdout.write(f"Auteurs projets mis à jour: {assigned}")

        # Reload with authors
        projects = list(
            Project.objects.select_related("created_by", "updated_by").prefetch_related(
                "documents", "images"
            )
        )

        count = 0
        for project in projects:
            count += self._seed_project_story(project, users)

        self.stdout.write(
            self.style.SUCCESS(
                f"OK — {count} activités réalistes. Total={ActivityLog.objects.count()}"
            )
        )
        self.stdout.write(
            "Voir: /admin/accounts/activitylog/  |  fiche utilisateur  |  "
            "manage.py user_activity --all"
        )

    def _assign_authors(self, projects: list[Project], users: list) -> int:
        changed = 0
        for i, project in enumerate(projects):
            creator = project.created_by or users[i % len(users)]
            updater = project.updated_by or users[(i + 1) % len(users)]
            fields = []
            if project.created_by_id != creator.pk:
                project.created_by = creator
                fields.append("created_by")
            if project.updated_by_id != updater.pk:
                project.updated_by = updater
                fields.append("updated_by")
            if fields:
                project.save(update_fields=[*fields, "updated_at"])
                changed += 1
        return changed

    def _seed_project_story(self, project: Project, users: list) -> int:
        creator = project.created_by or users[0]
        updater = project.updated_by or creator
        others = [u for u in users if u.pk not in {creator.pk, updater.pk}]
        helper = others[0] if others else updater

        created_at = project.created_at or (timezone.now() - timedelta(days=20))
        t0 = created_at
        n = 0

        n += self._log(
            actor=creator,
            action=ActivityLog.Action.CREATE,
            project=project,
            summary="Ajouté Projet",
            details=f"Création de {project.code} — {project.titre}",
            when=t0,
            model_name="project",
        )

        for i, doc in enumerate(list(project.documents.all()[:6])):
            fname = _basename(doc.fichier) or f"document-{i + 1}.pdf"
            actor = creator if i == 0 else random.choice([creator, updater, helper])
            n += self._log(
                actor=actor,
                action=ActivityLog.Action.UPLOAD,
                project=project,
                summary=f"Fichier ajouté ({doc.get_kind_display()})",
                details=fname,
                when=t0 + timedelta(hours=2 + i * 4, minutes=10 * i),
                model_name="projectdocument",
                object_id=str(doc.pk),
                object_repr=str(doc),
            )

        for i, img in enumerate(list(project.images.all()[:4])):
            fname = _basename(img.image) or f"photo-{i + 1}.jpg"
            n += self._log(
                actor=random.choice([creator, updater]),
                action=ActivityLog.Action.UPLOAD,
                project=project,
                summary="Fichier ajouté (Image)",
                details=fname,
                when=t0 + timedelta(days=1, hours=1 + i * 2),
                model_name="projectimage",
                object_id=str(img.pk),
                object_repr=str(img),
            )

        n += self._log(
            actor=updater,
            action=ActivityLog.Action.UPDATE,
            project=project,
            summary="Modifié Projet",
            details="Statut actuel du projet, Consistance du projet",
            when=t0 + timedelta(days=2, hours=3),
            model_name="project",
        )
        n += self._log(
            actor=updater,
            action=ActivityLog.Action.UPDATE,
            project=project,
            summary="Modifié Projet",
            details="Commune, Préfecture / Province",
            when=t0 + timedelta(days=3, hours=5),
            model_name="project",
        )

        docs = list(project.documents.all()[:1])
        if docs:
            old = _basename(docs[0].fichier) or "plan-v1.pdf"
            new = old.replace(".pdf", "-v2.pdf") if ".pdf" in old else f"v2-{old}"
            n += self._log(
                actor=updater,
                action=ActivityLog.Action.REPLACE,
                project=project,
                summary="Fichier remplacé (Fichier)",
                details=f"{old} → {new}",
                when=t0 + timedelta(days=5, hours=2),
                model_name="projectdocument",
                object_id=str(docs[0].pk),
                object_repr=str(docs[0]),
            )

        n += self._log(
            actor=helper,
            action=ActivityLog.Action.UPLOAD,
            project=project,
            summary="Ajouté Document annexe avec fichier",
            details=f"annexe-{project.code.lower()}.pdf",
            when=t0 + timedelta(days=6, hours=4),
            model_name="annexedocument",
        )
        n += self._log(
            actor=helper,
            action=ActivityLog.Action.REMOVE_FILE,
            project=project,
            summary="Fichier supprimé (Fichier)",
            details=f"brouillon-{project.code.lower()}.pdf",
            when=t0 + timedelta(days=7, hours=1),
            model_name="annexedocument",
        )
        n += self._log(
            actor=updater,
            action=ActivityLog.Action.UPDATE,
            project=project,
            summary="Modifié Structure de financement",
            details="Fonds propres FP, Crédit moyen terme CMT",
            when=t0 + timedelta(days=8, hours=3),
            model_name="structurefinancement",
        )
        n += self._log(
            actor=creator,
            action=ActivityLog.Action.CREATE,
            project=project,
            summary="Ajouté Planning d'exécution",
            details="Phases: Études, Viabilisation, Réception",
            when=t0 + timedelta(days=10, hours=2),
            model_name="planningexecution",
        )
        return n

    def _log(
        self,
        *,
        actor,
        action,
        project: Project,
        summary: str,
        details: str,
        when,
        model_name: str,
        object_id: str = "",
        object_repr: str = "",
    ) -> int:
        row = ActivityLog.objects.create(
            actor=actor,
            action=action,
            app_label="projects",
            model_name=model_name,
            object_id=object_id or str(project.pk),
            object_repr=(object_repr or f"{project.code} — {project.titre}")[:255],
            project_code=project.code,
            summary=summary,
            details=details,
        )
        ActivityLog.objects.filter(pk=row.pk).update(created_at=when)
        return 1
