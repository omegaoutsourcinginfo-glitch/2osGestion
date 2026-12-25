# Create your views here.
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol, TypedDict, TypeVar
from urllib.parse import quote_plus

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Prefetch, Q, QuerySet
from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import (
    AnnexeDocument,
    AnnexeDossier,
    Autorisation,
    FinancementDocument,
    Intervenant,
    PlanAutocadDocument,
    PlanAutocadDossier,
    PlanningDocument,
    PlanningExecution,
    ProgrammeTechnique,
    Project,
    ProjectDocument,
    ProjectImage,
    StructureFinancement,
    TerrainMere,
)

DocT = TypeVar("DocT", bound="DocumentWithFile")
RelatedT = TypeVar("RelatedT")


class UploadedFileLike(Protocol):
    name: str
    url: str
    size: int


class DocumentWithFile(Protocol):
    fichier: UploadedFileLike | None
    created_at: datetime


class FileInfo(TypedDict, total=False):
    label: str
    group: str
    url: str
    name: str
    kind: str
    previewable: bool
    size_label: str | None
    uploaded_at: datetime | None
    phase: str
    _kind: str
    id: int
    delete_url: str


class AnnexeRow(TypedDict):
    code: str
    label: str
    docs: list[FileInfo]
    filled: bool
    status: str


class AnnexeProgress(TypedDict):
    total: int
    filled: int
    pct: int
    label: str


class PlanningPhaseRow(TypedDict):
    code: str
    label: str
    docs: list[FileInfo]
    filled: bool


class PhotoInfo(TypedDict):
    url: str
    legende: str
    name: str


class SearchResult(TypedDict):
    code: str
    titre: str
    label: str
    kind: str
    kind_label: str
    url: str


SEARCH_KIND_LABELS: dict[str, str] = {
    "project": "Projet",
    "financement": "Planning financier",
    "planning": "Planning d'exécution",
    "annexe": "Annexes",
    "autocad": "Plans AutoCAD",
}


class RecentProject(TypedDict):
    code: str
    titre: str
    commune: str
    statut_actuel: str
    statut_label: str
    url: str


class DashboardUserRow(TypedDict):
    username: str
    full_name: str
    is_online: bool
    is_superuser: bool
    last_seen_at: str
    url: str


PI_TABS: list[tuple[str, str]] = [
    ("general", "Général"),
    ("localisation", "Localisation"),
    ("technique", "Technique"),
    ("intervenants", "Intervenants"),
    ("photos", "Photos"),
    ("financement", "Financement"),
    ("planning", "Planning"),
    ("fichiers", "Fichiers"),
    ("annexes", "Annexes"),
    ("autocad", "Plans AutoCAD"),
]

VALID_TABS: set[str] = {tab_id for tab_id, _label in PI_TABS}


class ProjectFiche(TypedDict):
    project: Project
    terrain: TerrainMere | None
    terrains: list[TerrainMere]
    titres_derives: list[TerrainMere]
    surface_totale_m2: Decimal | None
    autorisation: Autorisation | None
    programme: ProgrammeTechnique | None
    financement: StructureFinancement | None
    fp_pct: float
    cmt_pct: float
    cpc_doc: FileInfo | None
    documents: list[FileInfo]
    programme_docs: list[FileInfo]
    finance_docs: list[FileInfo]
    planning_docs: list[FileInfo]
    programme_has_docs: bool
    project_images: list[PhotoInfo]
    planning_phases: list[PlanningPhaseRow]
    planning_has_data: bool
    annexe_rows: list[AnnexeRow]
    annexes_has_docs: bool
    annexes_progress: AnnexeProgress
    annexes_edit_url: str
    autocad_docs: list[FileInfo]
    autocad_has_docs: bool
    autocad_edit_url: str
    planning_edit_url: str
    maps_url: str | None
    edit_url: str
    delete_url: str
    list_url: str
    crm_url: str
    active_tab: str
    pi_tabs: list[tuple[str, str]]


class DashboardData(TypedDict):
    dash_project: ProjectFiche | None
    dash_today: date
    dash_total: int
    dash_instruction: int
    dash_execution: int
    dash_recent: list[RecentProject]
    dash_pct_instruction: int
    dash_pct_execution: int
    dash_users_total: int
    dash_users_online: int
    dash_users: list[DashboardUserRow]


def _typed_list(items: Iterable[RelatedT], item_type: type[RelatedT]) -> list[RelatedT]:
    """Build a typed list (avoids list[Any] from Django QuerySet without stubs)."""
    result: list[RelatedT] = []
    for item in items:
        if isinstance(item, item_type):
            result.append(item)
    return result


def _project_documents(project: Project) -> list[ProjectDocument]:
    return _typed_list(project.documents.all(), ProjectDocument)


def _financement_documents(financement: StructureFinancement) -> list[FinancementDocument]:
    return _typed_list(financement.documents.all(), FinancementDocument)


def _planning_documents(planning: PlanningExecution) -> list[PlanningDocument]:
    return _typed_list(planning.documents.all(), PlanningDocument)


def _annexe_documents(dossier: AnnexeDossier) -> list[AnnexeDocument]:
    return _typed_list(dossier.documents.all(), AnnexeDocument)


def _autocad_documents(dossier: PlanAutocadDossier) -> list[PlanAutocadDocument]:
    return _typed_list(dossier.documents.all(), PlanAutocadDocument)


def _autocad_document_label(document: PlanAutocadDocument) -> str:
    name = (getattr(document.fichier, "name", "") or "").rsplit("/", 1)[-1]
    return name or "Plan AutoCAD (.dwg)"


def _add_autocad_meta(info: FileInfo, document: PlanAutocadDocument) -> None:
    info["id"] = document.pk
    info["delete_url"] = reverse(
        "projects:autocad_document_delete",
        args=[document.dossier.project.code, document.pk],
    )


def _project_images(project: Project) -> list[ProjectImage]:
    return _typed_list(project.images.all(), ProjectImage)


def _project_document_label(document: ProjectDocument) -> str:
    return document.get_kind_tree_display()


def _planning_document_label(document: PlanningDocument) -> str:
    return document.get_phase_display()


def _annexe_document_label(document: AnnexeDocument) -> str:
    return document.get_kind_display()


def _add_planning_phase(info: FileInfo, document: PlanningDocument) -> None:
    info["phase"] = document.phase


def _add_annexe_kind(info: FileInfo, document: AnnexeDocument) -> None:
    info["_kind"] = document.kind


class FileHelper:
    @staticmethod
    def percent(part: float | int, total: float | int) -> int:
        if not total:
            return 0
        return round(part / total * 100)

    @staticmethod
    def get_related(
        project: Project,
        relation_name: str,
        related_type: type[RelatedT],
    ) -> RelatedT | None:
        try:
            related = getattr(project, relation_name)
        except ObjectDoesNotExist:
            return None
        if isinstance(related, related_type):
            return related
        return None

    @staticmethod
    def file_type(file_field: UploadedFileLike) -> str:
        name = (file_field.name or "").lower()
        if name.endswith(".pdf"):
            return "pdf"
        if name.endswith((".jpg", ".jpeg", ".png", ".gif", ".webp")):
            return "image"
        return "file"

    @staticmethod
    def file_size_text(num_bytes: float | int | None) -> str | None:
        if num_bytes is None:
            return None
        try:
            size = float(num_bytes)
        except (TypeError, ValueError):
            return None
        if size < 1024:
            return f"{int(size)} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"

    @classmethod
    def make_file_info(
        cls,
        label: str,
        file_field: UploadedFileLike | None,
        group: str,
        uploaded_at: datetime | None = None,
    ) -> FileInfo | None:
        if not file_field:
            return None

        kind = cls.file_type(file_field)
        try:
            size_bytes: int | None = file_field.size
        except Exception:
            size_bytes = None

        file_name = file_field.name.rsplit("/", 1)[-1]
        return {
            "label": label,
            "group": group,
            "url": file_field.url,
            "name": file_name,
            "kind": kind,
            "previewable": kind in {"pdf", "image"},
            "size_label": cls.file_size_text(size_bytes),
            "uploaded_at": uploaded_at,
        }

    @classmethod
    def list_uploaded_files(
        cls,
        document_list: Iterable[DocT] | None,
        group: str,
        label: str | None = None,
        get_label: Callable[[DocT], str] | None = None,
        add_extra: Callable[[FileInfo, DocT], None] | None = None,
    ) -> list[FileInfo]:
        result: list[FileInfo] = []
        if not document_list:
            return result

        for document in document_list:
            if get_label is not None:
                file_label = get_label(document)
            else:
                file_label = label or ""

            info = cls.make_file_info(
                label=file_label,
                file_field=document.fichier,
                group=group,
                uploaded_at=document.created_at,
            )
            if not info:
                continue

            if add_extra is not None:
                add_extra(info, document)

            result.append(info)

        return result


# Project ViewSet
class ProjectViewSet:
    queryset: QuerySet[Project] = Project.objects.all()
    ordering_fields: list[str] = ["-updated_at", "-code"]
    search_fields: list[str] = ["titre", "code"]

    def get_queryset(self) -> QuerySet[Project]:
        return self.queryset.select_related("created_by", "updated_by").prefetch_related(
            Prefetch(
                "intervenants",
                queryset=Intervenant.objects.order_by("nom_ou_cabinet"),
            ),
            Prefetch(
                "documents",
                queryset=ProjectDocument.objects.order_by("kind", "-created_at"),
            ),
            Prefetch(
                "images",
                queryset=ProjectImage.objects.order_by("ordre", "-created_at"),
            ),
            Prefetch(
                "structure_financement__documents",
                queryset=FinancementDocument.objects.order_by("-created_at"),
            ),
            Prefetch(
                "planning_execution__documents",
                queryset=PlanningDocument.objects.order_by("phase", "-created_at"),
            ),
            Prefetch(
                "annexe_dossier__documents",
                queryset=AnnexeDocument.objects.order_by("kind", "-created_at"),
            ),
            Prefetch(
                "plan_autocad_dossier__documents",
                queryset=PlanAutocadDocument.objects.order_by("-created_at"),
            ),
        )

    def get_object(self, code: str) -> Project | None:
        return self.get_queryset().filter(code__iexact=code).first()

    def retrieve(self, project: Project) -> ProjectFiche:
        financement = self._get_financement(project)
        fp_pct, cmt_pct = self.finance_percents(financement)
        cpc_doc = None
        if financement is not None and financement.cpc_excel:
            cpc_doc = FileHelper.make_file_info(
                label="CPC Excel",
                file_field=financement.cpc_excel,
                group="Financement",
                uploaded_at=getattr(financement, "updated_at", None),
            )

        all_docs = self.documents(project)
        programme_docs = [d for d in all_docs if d["group"] == "Programme technique"]
        finance_docs = [
            d
            for d in all_docs
            if d["group"] == "Financement" and d.get("label") != "CPC Excel"
        ]
        planning_docs = [d for d in all_docs if d["group"] == "Planning"]

        planning_phases = self.planning_phases(project)
        annexe_rows = self.annexe_rows(project)

        planning_has_data = False
        for phase in planning_phases:
            if phase["filled"]:
                planning_has_data = True
                break

        annexes_has_docs = False
        for row in annexe_rows:
            if row["filled"]:
                annexes_has_docs = True
                break

        autocad_docs = self.autocad_documents(project)

        return {
            "project": project,
            "terrain": self._get_terrain(project),
            "terrains": self._get_terrains(project),
            "titres_derives": self._get_titres_derives(project),
            "surface_totale_m2": self._surface_totale_m2(project),
            "autorisation": self._get_autorisation(project),
            "programme": self._get_programme(project),
            "financement": financement,
            "fp_pct": fp_pct,
            "cmt_pct": cmt_pct,
            "cpc_doc": cpc_doc,
            "documents": all_docs,
            "programme_docs": programme_docs,
            "finance_docs": finance_docs,
            "planning_docs": planning_docs,
            "programme_has_docs": len(programme_docs) > 0,
            "project_images": self.photos(project),
            "planning_phases": planning_phases,
            "planning_has_data": planning_has_data,
            "annexe_rows": annexe_rows,
            "annexes_has_docs": annexes_has_docs,
            "annexes_progress": self.annexe_progress(annexe_rows),
            "annexes_edit_url": self.annexe_edit_link(project),
            "autocad_docs": autocad_docs,
            "autocad_has_docs": len(autocad_docs) > 0,
            "autocad_edit_url": self.autocad_edit_link(project),
            "planning_edit_url": self.planning_edit_link(project),
            "maps_url": self.google_maps_link(project),
            "edit_url": reverse("admin:projects_project_change", args=[project.pk]),
            "delete_url": reverse("admin:projects_project_delete", args=[project.pk]),
            "list_url": reverse("admin:index"),
            "crm_url": f"{reverse('admin:index')}?projet={project.code}",
            "active_tab": "general",
            "pi_tabs": PI_TABS,
        }

    def _get_terrains(self, project: Project) -> list[TerrainMere]:
        return list(
            project.terrain_mere.filter(nature=TerrainMere.NatureTitre.MERE)
        )

    def _get_titres_derives(self, project: Project) -> list[TerrainMere]:
        return list(
            project.terrain_mere.filter(nature=TerrainMere.NatureTitre.DERIVE)
        )

    def _surface_totale_m2(self, project: Project) -> Decimal | None:
        """Sum title surfaces in m². Hectares are converted (1 ha = 10 000 m²)."""
        total = Decimal("0")
        found = False
        for item in project.terrain_mere.all():
            if item.superficie_totale is None:
                continue
            found = True
            value = item.superficie_totale
            if item.superficie_unite == TerrainMere.UniteSuperficie.HA:
                value *= Decimal("10000")
            total += value
        return total if found else None

    def _get_terrain(self, project: Project) -> TerrainMere | None:
        terrains = self._get_terrains(project)
        return terrains[0] if terrains else None

    def _get_autorisation(self, project: Project) -> Autorisation | None:
        return FileHelper.get_related(project, "autorisation", Autorisation)

    def _get_programme(self, project: Project) -> ProgrammeTechnique | None:
        return FileHelper.get_related(project, "programme_technique", ProgrammeTechnique)

    def _get_financement(self, project: Project) -> StructureFinancement | None:
        return FileHelper.get_related(project, "structure_financement", StructureFinancement)

    def _get_planning(self, project: Project) -> PlanningExecution | None:
        return FileHelper.get_related(project, "planning_execution", PlanningExecution)

    def _get_annexe_dossier(self, project: Project) -> AnnexeDossier | None:
        return FileHelper.get_related(project, "annexe_dossier", AnnexeDossier)

    def _get_autocad_dossier(self, project: Project) -> PlanAutocadDossier | None:
        return FileHelper.get_related(project, "plan_autocad_dossier", PlanAutocadDossier)

    def documents(self, project: Project) -> list[FileInfo]:
        documents: list[FileInfo] = []

        documents += FileHelper.list_uploaded_files(
            document_list=_project_documents(project),
            group="Programme technique",
            get_label=_project_document_label,
        )

        financement = self._get_financement(project)
        if financement is not None:
            cpc_info = FileHelper.make_file_info(
                label="CPC Excel",
                file_field=financement.cpc_excel or None,
                group="Financement",
                uploaded_at=getattr(financement, "updated_at", None),
            )
            if cpc_info is not None:
                documents.append(cpc_info)
            documents += FileHelper.list_uploaded_files(
                document_list=_financement_documents(financement),
                group="Financement",
                label="Document financement",
            )

        planning = self._get_planning(project)
        if planning is not None:
            documents += FileHelper.list_uploaded_files(
                document_list=_planning_documents(planning),
                group="Planning",
                get_label=_planning_document_label,
                add_extra=_add_planning_phase,
            )

        for row in self.annexe_rows(project):
            documents += row["docs"]

        documents += self.autocad_documents(project)

        return documents

    def autocad_documents(self, project: Project) -> list[FileInfo]:
        dossier = self._get_autocad_dossier(project)
        if dossier is None:
            return []
        return FileHelper.list_uploaded_files(
            document_list=_autocad_documents(dossier),
            group="Plans AutoCAD",
            get_label=_autocad_document_label,
            add_extra=_add_autocad_meta,
        )

    def autocad_edit_link(self, project: Project) -> str:
        dossier = self._get_autocad_dossier(project)
        if dossier is not None:
            return (
                reverse(
                    "admin:projects_planautocaddossier_change",
                    args=[dossier.pk],
                )
                + "#documents"
            )
        add_url = reverse("admin:projects_planautocaddossier_add")
        return f"{add_url}?project={project.pk}#documents"

    def annexe_rows(self, project: Project) -> list[AnnexeRow]:
        dossier = self._get_annexe_dossier(project)

        files_by_kind: dict[str, list[FileInfo]] = {}
        for code, label in AnnexeDocument.Kind.choices:
            files_by_kind[str(code)] = []

        uploaded: list[FileInfo] = []
        if dossier is not None:
            uploaded = FileHelper.list_uploaded_files(
                document_list=_annexe_documents(dossier),
                group="Annexes",
                get_label=_annexe_document_label,
                add_extra=_add_annexe_kind,
            )

        for info in uploaded:
            kind_code = info.pop("_kind", None)
            if kind_code in files_by_kind:
                files_by_kind[kind_code].append(info)

        rows: list[AnnexeRow] = []
        for code, label in AnnexeDocument.Kind.choices:
            kind_code = str(code)
            files = files_by_kind[kind_code]
            has_file = len(files) > 0
            rows.append(
                {
                    "code": kind_code,
                    "label": str(label),
                    "docs": files,
                    "filled": has_file,
                    "status": "Fourni" if has_file else "En attente",
                }
            )
        return rows

    def annexe_progress(self, rows: list[AnnexeRow]) -> AnnexeProgress:
        total = len(rows)
        filled = 0
        for row in rows:
            if row["filled"]:
                filled += 1

        pct = FileHelper.percent(filled, total)
        return {
            "total": total,
            "filled": filled,
            "pct": pct,
            "label": f"{filled}/{total} documents fournis ({pct}%)",
        }

    def annexe_edit_link(self, project: Project) -> str:
        dossier = self._get_annexe_dossier(project)
        if dossier is not None:
            return reverse("admin:projects_annexedossier_change", args=[dossier.pk])
        add_url = reverse("admin:projects_annexedossier_add")
        return f"{add_url}?project={project.pk}"

    def planning_edit_link(self, project: Project) -> str:
        planning = self._get_planning(project)
        if planning is not None:
            return reverse("admin:projects_planningexecution_change", args=[planning.pk])
        add_url = reverse("admin:projects_planningexecution_add")
        return f"{add_url}?project={project.pk}"

    def google_maps_link(self, project: Project) -> str | None:
        parts: list[str] = []
        for value in (
            project.situation_localisation,
            project.commune,
            project.prefecture,
            "Maroc",
        ):
            text = (value or "").strip()
            if text:
                parts.append(text)

        if not parts:
            return None

        query = ", ".join(parts)
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}"

    def planning_phases(self, project: Project) -> list[PlanningPhaseRow]:
        planning = self._get_planning(project)

        files_by_phase: dict[str, list[FileInfo]] = {}
        for code, label in PlanningDocument.Phase.choices:
            files_by_phase[str(code)] = []

        uploaded: list[FileInfo] = []
        if planning is not None:
            uploaded = FileHelper.list_uploaded_files(
                document_list=_planning_documents(planning),
                group="Planning",
                get_label=_planning_document_label,
                add_extra=_add_planning_phase,
            )

        for info in uploaded:
            phase_code = info.get("phase")
            if phase_code in files_by_phase:
                files_by_phase[phase_code].append(info)

        rows: list[PlanningPhaseRow] = []
        for code, label in PlanningDocument.Phase.choices:
            phase_code = str(code)
            files = files_by_phase[phase_code]
            rows.append(
                {
                    "code": phase_code,
                    "label": str(label),
                    "docs": files,
                    "filled": len(files) > 0,
                }
            )
        return rows

    def photos(self, project: Project) -> list[PhotoInfo]:
        photos: list[PhotoInfo] = []
        image_list = _project_images(project)
        if not image_list:
            return photos

        for image in image_list:
            if not image.image:
                continue
            photos.append(
                {
                    "url": image.image.url,
                    "legende": image.legende,
                    "name": image.image.name.rsplit("/", 1)[-1],
                }
            )
        return photos

    def finance_percents(
        self,
        financement: StructureFinancement | None,
    ) -> tuple[float, float]:
        if financement is None:
            return 0.0, 0.0

        total = float(financement.investissement_total or 0)
        if total <= 0:
            return 0.0, 0.0

        fp = round(float(financement.fonds_propres_fp) / total * 100, 1)
        cmt = round(float(financement.credit_moyen_terme_cmt) / total * 100, 1)
        return fp, cmt

    def search(self, q: str = "") -> list[SearchResult]:
        """Project-only search (dashboard recent filter) — first letter of code/title."""
        projects = Project.objects.filter(is_archived=False).order_by("-code")
        letter = _first_letter(q)
        if letter:
            projects = projects.filter(_prefix_q(letter, "titre", "code"))

        results: list[SearchResult] = []
        for project in projects[:12]:
            results.append(
                {
                    "code": project.code,
                    "titre": project.titre,
                    "label": f"{project.code} — {project.titre}",
                    "kind": "project",
                    "kind_label": SEARCH_KIND_LABELS["project"],
                    "url": f"{reverse('admin:index')}?projet={project.code}",
                }
            )
        return results


def _first_letter(q: str) -> str:
    """Keep only the first typed character for search matching."""
    q = (q or "").strip()
    return q[:1] if q else ""


def _prefix_q(q: str, *fields: str) -> Q:
    """Match only the first letter at the start of the given fields."""
    letter = _first_letter(q)
    query = Q()
    if not letter:
        return query
    for field in fields:
        query |= Q(**{f"{field}__istartswith": letter})
    return query


def _related_prefix_q(q: str) -> Q:
    return _prefix_q(q, "project__titre", "project__code")


def global_admin_search(q: str = "", per_kind: int = 8) -> list[SearchResult]:
    """Search Projets + Planning financier + Planning d'exécution + Annexes.

    Uses only the first typed letter against the start of code/title.
    """
    q = _first_letter(q)
    if not q:
        return []

    project_q = _prefix_q(q, "titre", "code")
    related_q = _related_prefix_q(q)
    results: list[SearchResult] = []

    for project in (
        Project.objects.filter(is_archived=False)
        .filter(project_q)
        .order_by("-code")[:per_kind]
    ):
        results.append(
            {
                "code": project.code,
                "titre": project.titre,
                "label": f"{project.code} — {project.titre}",
                "kind": "project",
                "kind_label": SEARCH_KIND_LABELS["project"],
                "url": project.get_absolute_url(),
            }
        )

    for obj in (
        StructureFinancement.objects.filter(project__is_archived=False)
        .filter(related_q)
        .select_related("project")
        .order_by("-project__code")[:per_kind]
    ):
        results.append(
            {
                "code": obj.project.code,
                "titre": obj.project.titre,
                "label": f"{obj.project.code} — {obj.project.titre}",
                "kind": "financement",
                "kind_label": SEARCH_KIND_LABELS["financement"],
                "url": f"{obj.project.get_absolute_url()}#financement",
            }
        )

    for obj in (
        PlanningExecution.objects.filter(project__is_archived=False)
        .filter(related_q)
        .select_related("project")
        .order_by("-project__code")[:per_kind]
    ):
        results.append(
            {
                "code": obj.project.code,
                "titre": obj.project.titre,
                "label": f"{obj.project.code} — {obj.project.titre}",
                "kind": "planning",
                "kind_label": SEARCH_KIND_LABELS["planning"],
                "url": f"{obj.project.get_absolute_url()}#planning",
            }
        )

    for obj in (
        AnnexeDossier.objects.filter(project__is_archived=False)
        .filter(related_q)
        .select_related("project")
        .order_by("-project__code")[:per_kind]
    ):
        results.append(
            {
                "code": obj.project.code,
                "titre": obj.project.titre,
                "label": f"{obj.project.code} — {obj.project.titre}",
                "kind": "annexe",
                "kind_label": SEARCH_KIND_LABELS["annexe"],
                "url": f"{obj.project.get_absolute_url()}#annexes",
            }
        )

    return results


# Dashboard ViewSet
class DashboardViewSet:
    queryset: QuerySet[Project] = Project.objects.filter(is_archived=False)
    ordering_fields: list[str] = ["-updated_at", "-code"]

    def get_queryset(self) -> QuerySet[Project]:
        return self.queryset.all()

    def list(self) -> DashboardData:
        active_projects = self.get_queryset()

        total = active_projects.count()
        instruction = active_projects.filter(
            statut_actuel=Project.StatutProjet.INSTRUCTION
        ).count()
        execution = active_projects.filter(
            statut_actuel=Project.StatutProjet.EXECUTION
        ).count()

        recent: list[RecentProject] = []
        latest = active_projects.order_by("-updated_at", "-code")[:12]
        for project in latest:
            recent.append(
                {
                    "code": project.code,
                    "titre": project.titre,
                    "commune": project.commune,
                    "statut_actuel": project.statut_actuel,
                    "statut_label": project.get_statut_actuel_display(),
                    "url": f"{reverse('admin:index')}?projet={project.code}",
                }
            )

        from accounts.services import dashboard_users

        users_data = dashboard_users()
        return {
            "dash_project": None,
            "dash_today": timezone.localdate(),
            "dash_total": total,
            "dash_instruction": instruction,
            "dash_execution": execution,
            "dash_recent": recent,
            "dash_pct_instruction": FileHelper.percent(instruction, total),
            "dash_pct_execution": FileHelper.percent(execution, total),
            "dash_users_total": users_data["dash_users_total"],
            "dash_users_online": users_data["dash_users_online"],
            "dash_users": users_data["dash_users"],
        }


def dashboard_callback(request: HttpRequest, context: DashboardData) -> DashboardData:
    selected_code = (
        request.GET.get("projet") or request.GET.get("project") or ""
    ).strip()

    if selected_code:
        project_view = ProjectViewSet()
        selected = project_view.get_object(selected_code)
        if selected:
            context["dash_project"] = project_view.retrieve(selected)
            context["dash_today"] = timezone.localdate()
            return context

    home = DashboardViewSet().list()
    context.update(home)
    return context


def _with_active_tab(fiche: ProjectFiche, active_tab: str) -> ProjectFiche:
    tab = active_tab if active_tab in VALID_TABS else "general"
    updated: ProjectFiche = dict(fiche)
    updated["active_tab"] = tab
    updated["pi_tabs"] = PI_TABS
    return updated


@staff_member_required
def project_detail(request: HttpRequest, code: str) -> HttpResponse:
    get_object_or_404(Project, code=code)
    admin_home = reverse("admin:index")
    return redirect(f"{admin_home}?projet={code}")


@staff_member_required
def project_search_autocomplete(request: HttpRequest) -> HttpResponse:
    q = (request.GET.get("q") or "").strip()
    target_id = (request.GET.get("target_id") or "search-autocomplete-results").strip()
    # Only allow known result host ids (sidebar vs changelist).
    if target_id not in {
        "search-autocomplete-results",
        "changelist-autocomplete-results",
    }:
        target_id = "search-autocomplete-results"
    if not q:
        # Empty query → hide dropdown (no “Aucun résultat” noise on focus).
        return HttpResponse(
            f'<div id="{target_id}" hidden></div>',
            content_type="text/html",
        )
    results = global_admin_search(q)
    return render(
        request,
        "projects/partials/search_autocomplete_results.html",
        {"results": results, "q": q, "target_id": target_id},
    )


@staff_member_required
def dashboard_home(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "projects/partials/dashboard_home.html",
        DashboardViewSet().list(),
    )


@staff_member_required
def dashboard_recent(request: HttpRequest) -> HttpResponse:
    q = (request.GET.get("q") or "").strip()
    if q:
        matches = ProjectViewSet().search(q)
        recent: list[RecentProject] = []
        for item in matches:
            project = Project.objects.filter(code=item["code"]).first()
            if project is None:
                continue
            recent.append(
                {
                    "code": project.code,
                    "titre": project.titre,
                    "commune": project.commune,
                    "statut_actuel": project.statut_actuel,
                    "statut_label": project.get_statut_actuel_display(),
                    "url": f"{reverse('admin:index')}?projet={project.code}",
                }
            )
    else:
        recent = DashboardViewSet().list()["dash_recent"]
    return render(
        request,
        "projects/partials/dashboard_recent_list.html",
        {"dash_recent": recent, "q": q},
    )


@staff_member_required
@require_GET
def financement_by_project(request: HttpRequest) -> JsonResponse:
    """
    AJAX: return existing FP / CMT / Total for a project.

    Used by financement_total.js when the user picks a Projet
    on Planning financier /add/.
    """
    project_id = request.GET.get("project")
    if not project_id:
        return JsonResponse({"ok": False, "error": "Projet manquant."}, status=400)
    if not Project.objects.filter(pk=project_id).exists():
        return JsonResponse({"ok": False, "error": "Projet introuvable."}, status=404)

    financement = (
        StructureFinancement.objects.filter(project_id=project_id)
        .only(
            "fonds_propres_fp",
            "credit_moyen_terme_cmt",
            "investissement_total",
        )
        .first()
    )
    if financement is None:
        return JsonResponse(
            {
                "ok": True,
                "exists": False,
                "fonds_propres_fp": "0.00",
                "credit_moyen_terme_cmt": "0.00",
                "investissement_total": "0.00",
                "investissement_total_display": "0,00",
            }
        )

    total = financement.investissement_total
    return JsonResponse(
        {
            "ok": True,
            "exists": True,
            "fonds_propres_fp": f"{financement.fonds_propres_fp:.2f}",
            "credit_moyen_terme_cmt": f"{financement.credit_moyen_terme_cmt:.2f}",
            "investissement_total": f"{total:.2f}",
            "investissement_total_display": (
                f"{total:,.2f}".replace(",", " ").replace(".", ",")
            ),
        }
    )


@staff_member_required
@require_POST
def cpc_preview_total(request: HttpRequest) -> JsonResponse:
    """
    AJAX preview: parse uploaded CPC .xlsx and return ligne-IV total.

    Called by financement_total.js when the user selects a CPC file
    (project tab or Planning financier form), before Enregistrer.
    """
    from django.conf import settings

    uploaded = request.FILES.get("cpc_excel")
    if uploaded is None:
        return JsonResponse({"ok": False, "error": "Aucun fichier CPC reçu."}, status=400)
    name = (uploaded.name or "").lower()
    if not name.endswith(".xlsx"):
        return JsonResponse(
            {"ok": False, "error": "Format invalide — utilisez un fichier .xlsx."},
            status=400,
        )
    max_size = getattr(settings, "MAX_UPLOAD_SIZE", 25 * 1024 * 1024)
    if uploaded.size and uploaded.size > max_size:
        return JsonResponse(
            {"ok": False, "error": "Fichier CPC trop volumineux."},
            status=400,
        )
    # .xlsx is a ZIP container; reject non-ZIP payloads despite .xlsx name.
    header = uploaded.read(4)
    if hasattr(uploaded, "seek"):
        uploaded.seek(0)
    if header != b"PK\x03\x04":
        return JsonResponse(
            {"ok": False, "error": "Format invalide — fichier .xlsx attendu."},
            status=400,
        )
    from .cpc_import import CpcImportError, extract_total_investissement

    try:
        total = extract_total_investissement(uploaded)
    except CpcImportError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    except Exception as exc:  # noqa: BLE001
        return JsonResponse(
            {"ok": False, "error": f"Impossible de lire le fichier CPC : {exc}"},
            status=400,
        )
    return JsonResponse(
        {
            "ok": True,
            "total": f"{total:.2f}",
            # French display for the readonly Total investissement span.
            "total_display": f"{total:,.2f}".replace(",", " ").replace(".", ","),
        }
    )


@staff_member_required
def project_fiche(request: HttpRequest, code: str) -> HttpResponse:
    project_view = ProjectViewSet()
    selected = project_view.get_object(code)
    if selected is None:
        return HttpResponseBadRequest("Projet introuvable")
    fiche = _with_active_tab(project_view.retrieve(selected), "general")
    return render(request, "projects/partials/project_fiche_root.html", fiche)


@staff_member_required
def project_tab(request: HttpRequest, code: str, tab: str) -> HttpResponse:
    if tab not in VALID_TABS:
        return HttpResponseBadRequest("Onglet invalide")
    project_view = ProjectViewSet()
    selected = project_view.get_object(code)
    if selected is None:
        return HttpResponseBadRequest("Projet introuvable")
    fiche = _with_active_tab(project_view.retrieve(selected), tab)
    return render(
        request,
        "projects/partials/project_tab_content.html",
        {**fiche, "tab": tab},
    )


@staff_member_required
@require_POST
def autocad_document_delete(
    request: HttpRequest, code: str, pk: int
) -> HttpResponse:
    """Delete one AutoCAD plan from the project fiche."""
    if not request.user.has_perm("projects.delete_planautocaddocument"):
        return HttpResponseBadRequest("Permission refusée")

    project_view = ProjectViewSet()
    project = project_view.get_object(code)
    if project is None:
        return HttpResponseBadRequest("Projet introuvable")

    doc = get_object_or_404(
        PlanAutocadDocument,
        pk=pk,
        dossier__project=project,
    )
    if doc.fichier:
        doc.fichier.delete(save=False)
    doc.delete()

    # Refresh the AutoCAD block on the single-page fiche.
    if request.headers.get("HX-Request"):
        fiche = project_view.retrieve(project)
        return render(
            request,
            "projects/partials/project_autocad_section.html",
            fiche,
        )

    return redirect(f"{project.get_absolute_url()}#autocad")
