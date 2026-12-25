from django import forms
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin, StackedInline, TabularInline
from unfold.decorators import action
from unfold.enums import ActionVariant
from unfold.widgets import UnfoldAdminFileFieldWidget, UnfoldBooleanSwitchWidget

from .models import (
    AnnexeDocument,
    AnnexeDossier,
    ApprovisionnementDocument,
    Autorisation,
    FinancementDocument,
    Intervenant,
    InventaireDocument,
    InventaireDossier,
    MaterielDocument,
    MateriauxDocument,
    MateriauxDossier,
    PlanAutocadDocument,
    PlanAutocadDossier,
    PlanningApprovisionnement,
    PlanningDocument,
    PlanningExecution,
    PlanningMateriel,
    Project,
    ProjectDocument,
    ProjectImage,
    StructureFinancement,
    TerrainMere,
)


class FirstLetterSearchMixin:
    """Changelist search: match only the first typed letter at the start of fields."""

    def get_search_results(self, request, queryset, search_term):
        term = (search_term or "").strip()
        if not term:
            return queryset, False
        letter = term[0]
        query = Q()
        for field in self.get_search_fields(request):
            name = field.lstrip("^@=")
            query |= Q(**{f"{name}__istartswith": letter})
        return queryset.filter(query).distinct(), False


class AdminNotifyOnSaveMixin:
    """E-mail the admin (EMAIL_HOST_USER) after create/update in admin."""

    notify_label = None  # optional override of model verbose_name

    def _send_admin_notify(self, request, obj, *, created: bool) -> None:
        try:
            from .services import notify_admin_record_saved

            notify_admin_record_saved(
                obj,
                getattr(request, "user", None),
                created=created,
                label=self.notify_label
                or str(self.model._meta.verbose_name),
            )
        except Exception:  # noqa: BLE001
            import logging

            logging.getLogger(__name__).exception(
                "Admin notify e-mail failed for %s pk=%s",
                self.model._meta.label,
                getattr(obj, "pk", None),
            )

    def response_add(self, request, obj, post_url_continue=None):
        self._send_admin_notify(request, obj, created=True)
        return super().response_add(request, obj, post_url_continue)

    def response_change(self, request, obj):
        self._send_admin_notify(request, obj, created=False)
        return super().response_change(request, obj)


class EditUpdateActionsMixin:
    """Adds Modifier in the row three-dot menu."""

    actions_row = ["modifier"]

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier",
        permissions=["change"],
    )
    def modifier(self, request, object_id):
        opts = self.model._meta
        return redirect(
            reverse(f"admin:{opts.app_label}_{opts.model_name}_change", args=[object_id])
        )


class ProjectFicheListLinkMixin:
    """Changelist code/titre open the project fiche (optional tab hash)."""

    fiche_tab = ""

    def _fiche_url(self, project):
        url = project.get_absolute_url()
        tab = getattr(self, "fiche_tab", "") or ""
        if tab:
            return f"{url}#{tab}"
        return url

    def _fiche_link(self, project, text):
        return format_html(
            '<a class="project-detail-link" href="{}" data-detail-url="{}">{}</a>',
            self._fiche_url(project),
            self._fiche_url(project),
            text,
        )


class ProjectArchiveRowMixin:
    """Three-dot Voir archive + list Archives for models linked to Project."""

    archive_changelist_flag = "_related_project_changelist"
    actions_list = ["voir_archives"]

    def changelist_view(self, request, extra_context=None):
        setattr(request, self.archive_changelist_flag, True)
        return super().changelist_view(request, extra_context)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if getattr(request, self.archive_changelist_flag, False):
            if (
                "project__is_archived__exact" not in request.GET
                and "project__is_archived" not in request.GET
            ):
                qs = qs.filter(project__is_archived=False)
        return qs

    def _changelist_url(self):
        opts = self.model._meta
        return reverse(f"admin:{opts.app_label}_{opts.model_name}_changelist")

    def _toggle_project_archive(self, request, project):
        if project.is_archived:
            project.is_archived = False
            project.save(update_fields=["is_archived", "updated_at"])
            messages.success(request, f"{project.code} a été désarchivé.")
        else:
            project.is_archived = True
            project.save(update_fields=["is_archived", "updated_at"])
            messages.success(request, f"{project.code} a été archivé.")
        return redirect(self._changelist_url())

    @action(
        description="Archiver",
        icon="archive",
        variant=ActionVariant.DEFAULT,
        url_path="voir-archive",
        permissions=["change"],
    )
    def voir_archive(self, request, object_id):
        obj = self.get_object(request, object_id)
        if obj is None:
            return redirect(self._changelist_url())
        return self._toggle_project_archive(request, obj.project)

    @action(
        description="Archives",
        icon="inventory_2",
        url_path="voir-archives",
        permissions=["view"],
    )
    def voir_archives(self, request):
        return redirect(f"{self._changelist_url()}?project__is_archived__exact=1")


class SimpleSaveMixin:
    """Only show the primary Enregistrer button (hide save-and-continue / add-another)."""

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context.update(
            {
                "show_save_and_continue": False,
                "show_save_and_add_another": False,
            }
        )
        return super().changeform_view(request, object_id, form_url, extra_context)

    def modifier_row_change(self, request, object_id, fragment=""):
        """Open the change form. A POST here must save, including uploaded files.

        The row button URL is ``.../modifier-row/``. If the browser stays on that
        address, Enregistrer posts back to it. Redirecting a POST would drop the
        files and the page would look unchanged.
        """
        if request.method == "POST":
            return self.changeform_view(request, str(object_id))
        url = reverse(
            f"admin:{self.opts.app_label}_{self.opts.model_name}_change",
            args=[object_id],
        )
        return redirect(url + fragment)


class RebindInlinesToSavedParentMixin:
    """Fix inline saves when form.save() swaps to an existing OneToOne parent.

    Admin builds formsets against a placeholder instance. If the form later
    replaces ``instance`` with a row already in the DB (upsert-by-project),
    inlines still point at the unsaved placeholder and raise:
    ``save() prohibited … unsaved related object 'planning'``.
    """

    def save_related(self, request, form, formsets, change):
        parent = form.instance
        if parent.pk is None:
            parent.save()
        for formset in formsets:
            formset.instance = parent
            fk = getattr(formset, "fk", None)
            if fk is not None:
                for inline_form in formset.forms:
                    setattr(inline_form.instance, fk.name, parent)
        super().save_related(request, form, formsets, change)


class OptionalInlineFieldsMixin:
    """Project tabs: no field is required (empty tab is OK)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = False


class TerrainMereAdminForm(OptionalInlineFieldsMixin, forms.ModelForm):
    """Ignore model default on superficie_unite for empty extra inlines."""

    class Meta:
        model = TerrainMere
        fields = (
            "nature",
            "titre_foncier_mere",
            "suffixe",
            "superficie_totale",
            "superficie_unite",
        )

    def has_changed(self):
        if not super().has_changed():
            return False
        if self.instance.pk:
            return True
        # Default M2 / Titre mère alone must not mark a blank row as filled.
        return any(
            name not in {"superficie_unite", "nature"} for name in self.changed_data
        )

    def clean_nature(self):
        return self.cleaned_data.get("nature") or TerrainMere.NatureTitre.MERE


class TerrainMereInline(StackedInline):
    model = TerrainMere
    form = TerrainMereAdminForm
    fields = (
        "nature",
        "titre_foncier_mere",
        "suffixe",
        "superficie_totale",
        "superficie_unite",
    )
    extra = 1
    can_delete = True
    tab = True
    verbose_name = "Titre foncier"
    verbose_name_plural = "Titres fonciers"


class AutorisationAdminForm(OptionalInlineFieldsMixin, forms.ModelForm):
    class Meta:
        model = Autorisation
        fields = (
            "type_permis",
            "precision_autre",
            "numero_autorisation",
            "date_delivrance",
        )
        widgets = {
            "date_delivrance": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),
            "type_permis": forms.Select(attrs={"data-autre-precision": "1"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields.get("date_delivrance")
        if field is not None:
            field.input_formats = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]

    def has_changed(self):
        if not super().has_changed():
            return False
        if self.instance.pk:
            return True
        # Empty Permis tab must not create a blank Autorisation row.
        meaningful = (
            "type_permis",
            "precision_autre",
            "numero_autorisation",
            "date_delivrance",
        )
        return any(name in self.changed_data for name in meaningful)

    def clean(self):
        cleaned = super().clean()
        if not self.has_changed() and not self.instance.pk:
            return cleaned
        if cleaned.get("type_permis") == "AUTRE" and not (
            cleaned.get("precision_autre") or ""
        ).strip():
            self.add_error(
                "precision_autre",
                "Précisez le type de permis lorsque « Autre » est sélectionné.",
            )
        if cleaned.get("type_permis") != "AUTRE":
            cleaned["precision_autre"] = ""
        return cleaned


class AutorisationInline(StackedInline):
    model = Autorisation
    form = AutorisationAdminForm
    fields = (
        "type_permis",
        "precision_autre",
        "numero_autorisation",
        "date_delivrance",
    )
    can_delete = False
    extra = 1
    max_num = 1
    tab = True


class ProjectIntervenantThroughForm(OptionalInlineFieldsMixin, forms.ModelForm):
    """Intervenants are optional on the project form (empty extra row is OK)."""

    class Meta:
        model = Project.intervenants.through
        fields = ("intervenant",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "intervenant" in self.fields:
            self.fields["intervenant"].widget.attrs["data-placeholder"] = (
                "Rechercher un intervenant…"
            )

    def has_changed(self):
        if self.instance.pk:
            return super().has_changed()
        if not self.is_bound:
            return False
        return bool(str(self.data.get(self.add_prefix("intervenant"), "") or "").strip())


class IntervenantInline(TabularInline):
    model = Project.intervenants.through
    form = ProjectIntervenantThroughForm
    autocomplete_fields = ("intervenant",)
    # Show one empty row on add — with extra=0 the tab looked blank.
    extra = 1
    tab = True
    verbose_name = "Intervenant"
    verbose_name_plural = "Intervenants"
    show_change_link = False

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        formfield = super().formfield_for_foreignkey(db_field, request, **kwargs)
        if db_field.name == "intervenant" and formfield is not None:
            formfield.required = False
            formfield.widget.attrs["data-placeholder"] = "Rechercher un intervenant…"
            # Keep the row simple: select only (no ⋮ related links).
            widget = formfield.widget
            for attr in (
                "can_add_related",
                "can_change_related",
                "can_delete_related",
                "can_view_related",
            ):
                if hasattr(widget, attr):
                    setattr(widget, attr, False)
        return formfield


class ProjectDocumentAdminForm(OptionalInlineFieldsMixin, forms.ModelForm):
    class Meta:
        model = ProjectDocument
        fields = ("kind", "fichier")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "kind" in self.fields:
            # Tree in the select: Assainissement ▸ Assainissement / Eaux usées / Eaux pluviales
            self.fields["kind"].choices = ProjectDocument.Kind.grouped_choices()

    def has_changed(self):
        # Extra row with only the default "kind" select must not count as filled
        # (otherwise Django requires fichier and blocks Enregistrer).
        if self.instance.pk:
            return super().has_changed()
        file_name = self.add_prefix("fichier")
        if not self.files.get(file_name):
            return False
        return True

    def clean(self):
        cleaned = super().clean()
        fichier = cleaned.get("fichier")
        kind = cleaned.get("kind")
        if fichier and not kind:
            self.add_error("kind", "Indiquez le type de document.")
        return cleaned


class ProjectDocumentInline(TabularInline):
    model = ProjectDocument
    form = ProjectDocumentAdminForm
    # One empty row for UX; has_changed() ignores it until a file is chosen.
    extra = 1
    tab = True
    # Kind is already in the row select — hide redundant "Assainissement — A2606" titles.
    show_title = False
    fields = ("kind", "fichier")
    verbose_name = "Document technique"
    verbose_name_plural = "Documents techniques"


class ProjectImageAdminForm(OptionalInlineFieldsMixin, forms.ModelForm):
    class Meta:
        model = ProjectImage
        fields = ("image", "legende")

    def has_changed(self):
        if self.instance.pk:
            return super().has_changed()
        file_name = self.add_prefix("image")
        if not self.files.get(file_name):
            return False
        return True


class ProjectImageInline(TabularInline):
    model = ProjectImage
    form = ProjectImageAdminForm
    # One empty row for UX; has_changed() ignores it until an image is chosen.
    extra = 1
    tab = True
    fields = ("image", "legende")
    verbose_name = "Image"
    verbose_name_plural = "Images"


class StructureFinancementCpcForm(OptionalInlineFieldsMixin, forms.ModelForm):
    """
    Project-form CPC upload.

    On a new .xlsx, parse ligne IV and store it in investissement_total.
    Empty extra row is ignored until a file is chosen (has_changed).
    """

    class Meta:
        model = StructureFinancement
        fields = ("cpc_excel",)

    def has_changed(self):
        # Do not create a blank StructureFinancement when the CPC tab is empty.
        if self.instance.pk:
            return super().has_changed()
        return bool(self.files.get(self.add_prefix("cpc_excel")))

    def clean_cpc_excel(self):
        uploaded = self.cleaned_data.get("cpc_excel")
        if not uploaded:
            return uploaded
        file_key = self.add_prefix("cpc_excel")
        # Skip re-parse when the field still holds the already-saved file.
        if not self.files.get(file_key):
            return uploaded
        from .cpc_import import CpcImportError, extract_total_investissement

        try:
            total = extract_total_investissement(uploaded)
        except CpcImportError as exc:
            raise ValidationError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001
            raise ValidationError(
                f"Impossible de lire le fichier CPC Excel : {exc}"
            ) from exc
        # Stash IV amount for save(); rewind so FileField can store the upload.
        self.cleaned_data["_cpc_investissement_total"] = total
        if hasattr(uploaded, "seek"):
            uploaded.seek(0)
        return uploaded

    def save(self, commit=True):
        cpc_total = self.cleaned_data.get("_cpc_investissement_total")
        if cpc_total is not None:
            self.instance.apply_cpc_total(cpc_total)
        return super().save(commit=commit)


class StructureFinancementInline(StackedInline):
    """
    Project admin tab « CPC / Investissement ».

    Shows CPC Excel upload + live Total investissement (DH).
    One row max (OneToOne with Project).
    """

    model = StructureFinancement
    form = StructureFinancementCpcForm
    fields = ("cpc_excel", "total_live")
    readonly_fields = ("total_live",)
    extra = 1
    max_num = 1
    can_delete = False
    tab = True
    verbose_name = "CPC / Investissement"
    verbose_name_plural = "CPC / Total investissement"

    @admin.display(description="Total investissement (DH)")
    def total_live(self, obj):
        # Class is updated by financement_total.js after CPC file selection.
        value = obj.investissement_total if obj and obj.pk else 0
        return format_html(
            '<span id="id_investissement_total_live" class="js-investissement-total-live font-semibold text-lg">{}</span>',
            f"{value:,.2f}".replace(",", " ").replace(".", ","),
        )


class FinancementDocumentAdminForm(forms.ModelForm):
    class Meta:
        model = FinancementDocument
        fields = ("fichier",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["fichier"].required = False

    def has_changed(self):
        if self.instance.pk:
            return super().has_changed()
        return bool(self.files.get(self.add_prefix("fichier")))


class FinancementDocumentInline(TabularInline):
    model = FinancementDocument
    form = FinancementDocumentAdminForm
    extra = 1
    fields = ("fichier",)
    verbose_name = "Document PDF"
    verbose_name_plural = "Documents financement"


class PlanningDocumentAdminForm(forms.ModelForm):
    class Meta:
        model = PlanningDocument
        fields = ("phase", "fichier")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Extra empty row: phase alone must not force a file.
        self.fields["phase"].required = False
        self.fields["fichier"].required = False

    def has_changed(self):
        if self.instance.pk:
            return super().has_changed()
        return bool(self.files.get(self.add_prefix("fichier")))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("fichier") and not cleaned.get("phase"):
            self.add_error("phase", "Indiquez la phase du document.")
        return cleaned


class PlanningDocumentInline(TabularInline):
    model = PlanningDocument
    form = PlanningDocumentAdminForm
    extra = 1
    fields = ("phase", "fichier")
    verbose_name = "PDF"
    verbose_name_plural = "PDFs par phase"
    tab = True


class AnnexeDocumentAdminForm(forms.ModelForm):
    class Meta:
        model = AnnexeDocument
        fields = ("kind", "fichier")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kind"].required = False
        self.fields["fichier"].required = False

    def has_changed(self):
        if self.instance.pk:
            return super().has_changed()
        return bool(self.files.get(self.add_prefix("fichier")))

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("fichier") and not cleaned.get("kind"):
            self.add_error("kind", "Indiquez le type de pièce.")
        return cleaned


class AnnexeDocumentInline(TabularInline):
    model = AnnexeDocument
    form = AnnexeDocumentAdminForm
    extra = 1
    fields = ("kind", "fichier")
    verbose_name = "Pièce jointe"
    verbose_name_plural = "Pièces jointes"
    tab = True


class ArchiveYesNoToggleWidget(UnfoldBooleanSwitchWidget):
    """Archivé: switch with explicit Non / Oui labels."""

    template_name = "admin/widgets/archive_yes_no_toggle.html"


@admin.register(Project)
class ProjectAdmin(FirstLetterSearchMixin, SimpleSaveMixin, ModelAdmin):
    # No bulk checkboxes on the changelist.
    actions = None
    change_list_template = "admin/projects/project/change_list.html"
    change_form_show_cancel_button = True
    list_display = (
        "code_link",
        "titre_link",
        "statut_link",
        "created_by_display",
        "updated_by_display",
    )
    list_display_links = None
    list_per_page = 10
    show_full_result_count = False
    list_select_related = ("created_by", "updated_by")
    search_fields = ("^code", "^titre")
    list_filter = ("statut_actuel", "is_archived", "prefecture", "commune", "created_by")
    ordering = ("-code",)
    readonly_fields = (
        "code_display",
        "created_at",
        "updated_at",
        "created_by",
        "updated_by",
    )
    inlines = (
        TerrainMereInline,
        AutorisationInline,
        IntervenantInline,
        ProjectDocumentInline,
        ProjectImageInline,
        StructureFinancementInline,
    )
    # Skip "modifier" on the change form itself — it only crowded the header.
    actions_detail = ["voir_fiche", "modifier_financement", "modifier_planning"]
    actions_list = ["voir_archives"]
    # Three-dot row menu: Fiche + Modifier + Voir archive
    actions_row = ["voir_fiche", "modifier", "voir_archive"]

    class Media:
        js = (
            "projects/js/autre_precision.js",
            "projects/js/financement_total.js",
            "projects/js/changelist_row_detail.js",
        )

    fieldsets = (
        ("Identification", {"fields": ("code_display", "titre", "statut_actuel", "is_archived")}),
        ("Localisation", {"fields": ("prefecture", "commune", "situation_localisation", "voie_acces")}),
        ("Description", {"fields": ("consistance_globale", "nombre_lots", "emprise_servitudes")}),
        (
            "Historique",
            {
                "fields": (
                    ("created_by", "created_at"),
                    ("updated_by", "updated_at"),
                )
            },
        ),
    )

    def has_delete_permission(self, request, obj=None):
        # Only Super Admin may delete a project (not Utilisateur).
        return bool(getattr(request.user, "is_superuser", False))

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if db_field.name == "is_archived" and formfield is not None:
            formfield.widget = ArchiveYesNoToggleWidget()
        return formfield

    def changelist_view(self, request, extra_context=None):
        # Mark changelist so get_queryset can hide archived rows by default.
        request._project_changelist = True
        # The custom row menu needs this; Django only provides has_add_permission.
        extra_context = {
            **(extra_context or {}),
            "has_change_permission": self.has_change_permission(request),
        }
        return super().changelist_view(request, extra_context)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        # Default list: active projects only (unless filtering archives explicitly).
        if getattr(request, "_project_changelist", False):
            if "is_archived__exact" not in request.GET and "is_archived" not in request.GET:
                qs = qs.filter(is_archived=False)
        return qs

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return (
                ("Identification", {"fields": ("code_display", "titre", "statut_actuel")}),
                ("Localisation", {"fields": ("prefecture", "commune", "situation_localisation", "voie_acces")}),
                ("Description", {"fields": ("consistance_globale", "nombre_lots", "emprise_servitudes")}),
            )
        return self.fieldsets

    def save_model(self, request, obj, form, change):
        user = request.user if request.user.is_authenticated else None
        if not change and user is not None and obj.created_by_id is None:
            obj.created_by = user
        if user is not None:
            obj.updated_by = user
        changed_fields = list(getattr(form, "changed_data", []) or [])
        super().save_model(request, obj, form, change)
        # Notify staff by e-mail (create / edit) — never block the save.
        try:
            from .services import notify_project_saved

            notify_project_saved(
                obj,
                user,
                created=not change,
                changed_fields=changed_fields,
            )
        except Exception:  # noqa: BLE001
            import logging

            logging.getLogger(__name__).exception(
                "Project notify e-mail failed for %s", getattr(obj, "code", obj.pk)
            )

    @admin.display(description="Créé par", ordering="created_by")
    def created_by_display(self, obj):
        if obj.created_by_id and obj.created_by:
            name = obj.created_by.get_full_name() or obj.created_by.email
            return name
        return "—"

    @admin.display(description="Modifié par", ordering="updated_by")
    def updated_by_display(self, obj):
        if obj.updated_by_id and obj.updated_by:
            name = obj.updated_by.get_full_name() or obj.updated_by.email
            return name
        return "—"

    @admin.display(description="Code")
    def code_display(self, obj):
        if obj and obj.code:
            return obj.code
        # Only a preview: another project saved first would take this code.
        return Project.next_code()

    def _detail_link(self, obj, text):
        return format_html(
            '<a class="project-detail-link" href="{}" data-detail-url="{}">{}</a>',
            obj.get_absolute_url(),
            obj.get_absolute_url(),
            text,
        )

    @admin.display(description="Code", ordering="code")
    def code_link(self, obj):
        return self._detail_link(obj, obj.code)

    @admin.display(description="Titre du projet", ordering="titre")
    def titre_link(self, obj):
        return self._detail_link(obj, obj.titre)

    @admin.display(description="Statut actuel du projet", ordering="statut_actuel")
    def statut_link(self, obj):
        return self._detail_link(obj, obj.get_statut_actuel_display())

    def get_actions(self, request):
        return {}

    @action(
        description="Fiche",
        icon="visibility",
        variant=ActionVariant.PRIMARY,
        url_path="voir-fiche",
        permissions=["view"],
    )
    def voir_fiche(self, request, object_id):
        project = self.get_object(request, object_id)
        return redirect(project.get_absolute_url())

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier",
        permissions=["change"],
    )
    def modifier(self, request, object_id):
        return redirect(
            reverse("admin:projects_project_change", args=[object_id])
        )

    @action(
        description="Archiver",
        icon="archive",
        variant=ActionVariant.DEFAULT,
        url_path="voir-archive",
        permissions=["change"],
    )
    def voir_archive(self, request, object_id):
        project = self.get_object(request, object_id)
        if project is None:
            return redirect(reverse("admin:projects_project_changelist"))
        if project.is_archived:
            project.is_archived = False
            project.save(update_fields=["is_archived", "updated_at"])
            messages.success(request, f"{project.code} a été désarchivé.")
        else:
            project.is_archived = True
            project.save(update_fields=["is_archived", "updated_at"])
            messages.success(request, f"{project.code} a été archivé.")
        return redirect(reverse("admin:projects_project_changelist"))

    @action(
        description="Archives",
        icon="inventory_2",
        url_path="voir-archives",
        permissions=["view"],
    )
    def voir_archives(self, request):
        return redirect(
            f"{reverse('admin:projects_project_changelist')}?is_archived__exact=1"
        )

    @action(
        description="Financement",
        icon="payments",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-financement",
        permissions=["projects.change_structurefinancement"],
    )
    def modifier_financement(self, request, object_id):
        project = self.get_object(request, object_id)
        financement = StructureFinancement.objects.filter(project=project).first()
        if financement is None:
            return redirect(
                f"{reverse('admin:projects_structurefinancement_add')}?project={project.pk}"
            )
        return redirect(
            reverse("admin:projects_structurefinancement_change", args=[financement.pk])
        )

    @action(
        description="Planning",
        icon="calendar_month",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-planning",
        permissions=["projects.change_planningexecution"],
    )
    def modifier_planning(self, request, object_id):
        project = self.get_object(request, object_id)
        planning = PlanningExecution.objects.filter(project=project).first()
        if planning is None:
            return redirect(
                f"{reverse('admin:projects_planningexecution_add')}?project={project.pk}"
            )
        return redirect(
            reverse("admin:projects_planningexecution_change", args=[planning.pk])
        )


class IntervenantAdminForm(forms.ModelForm):
    class Meta:
        model = Intervenant
        fields = (
            "type_intervenant",
            "precision_autre",
            "nom_ou_cabinet",
            "contact",
        )
        widgets = {
            "type_intervenant": forms.Select(attrs={"data-autre-precision": "1"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "precision_autre" in self.fields:
            self.fields["precision_autre"].required = False

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("type_intervenant") == "AUTRE" and not (
            cleaned.get("precision_autre") or ""
        ).strip():
            self.add_error(
                "precision_autre",
                "Précisez le type d'intervenant lorsque « Autre » est sélectionné.",
            )
        if cleaned.get("type_intervenant") != "AUTRE":
            cleaned["precision_autre"] = ""
        return cleaned


@admin.register(Intervenant)
class IntervenantAdmin(AdminNotifyOnSaveMixin, EditUpdateActionsMixin, ModelAdmin):
    form = IntervenantAdminForm
    list_display = ("nom_ou_cabinet", "type_intervenant", "precision_autre", "contact")
    search_fields = ("nom_ou_cabinet", "contact", "precision_autre")
    list_filter = ("type_intervenant",)
    fields = ("type_intervenant", "precision_autre", "nom_ou_cabinet", "contact")

    class Media:
        js = ("projects/js/autre_precision.js",)

    def has_module_permission(self, request):
        # Hidden from the sidebar; reached from the project page's Intervenants tab.
        return False


class StructureFinancementAdminForm(forms.ModelForm):
    """Show every project; saving an already-financed project updates that row."""

    class Meta:
        model = StructureFinancement
        # CPC Excel upload hidden from this form (kept on the model).
        exclude = ("cpc_excel", "investissement_total")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # FP / CMT optional (default 0) — no red asterisk.
        for name in ("fonds_propres_fp", "credit_moyen_terme_cmt"):
            if name in self.fields:
                self.fields[name].required = False

    def clean_fonds_propres_fp(self):
        value = self.cleaned_data.get("fonds_propres_fp")
        return value if value is not None else 0

    def clean_credit_moyen_terme_cmt(self):
        value = self.cleaned_data.get("credit_moyen_terme_cmt")
        return value if value is not None else 0

    def validate_unique(self):
        exclude = self._get_validation_exclusions()
        if not self.instance.pk:
            exclude.add("project")
        try:
            self.instance.validate_unique(exclude=exclude)
        except ValidationError as error:
            self._update_errors(error)

    def save(self, commit=True):
        # FP/CMT are independent from Total on this form.
        # Keep stored Total (CPC IV) when updating an existing financement.
        if not self.instance.pk:
            existing = StructureFinancement.objects.filter(
                project=self.cleaned_data["project"]
            ).first()
            if existing is not None:
                existing.fonds_propres_fp = self.cleaned_data["fonds_propres_fp"]
                existing.credit_moyen_terme_cmt = self.cleaned_data[
                    "credit_moyen_terme_cmt"
                ]
                self.instance = existing
                if commit:
                    # Avoid model.save() recomputing Total = FP+CMT when no CPC file.
                    existing.save(
                        update_fields=[
                            "fonds_propres_fp",
                            "credit_moyen_terme_cmt",
                            "updated_at",
                        ]
                    )
                    self._save_m2m()
                else:
                    self.save_m2m = self._save_m2m
                return existing

        if not self.instance.pk and not self.instance.investissement_total:
            self.instance.investissement_total = (
                self.cleaned_data["fonds_propres_fp"]
                + self.cleaned_data["credit_moyen_terme_cmt"]
            )
        return super().save(commit=commit)


@admin.register(StructureFinancement)
class StructureFinancementAdmin(
    FirstLetterSearchMixin,
    AdminNotifyOnSaveMixin,
    ProjectFicheListLinkMixin,
    RebindInlinesToSavedParentMixin,
    ProjectArchiveRowMixin,
    SimpleSaveMixin,
    ModelAdmin,
):
    form = StructureFinancementAdminForm
    notify_label = "Planning financier"
    fiche_tab = "financement"
    # No bulk checkboxes on the changelist.
    actions = None
    autocomplete_fields = ("project",)
    list_display = (
        "project_code",
        "project_titre",
        "fonds_propres_fp",
        "credit_moyen_terme_cmt",
        "investissement_total",
    )
    list_display_links = None
    list_per_page = 10
    show_full_result_count = False
    list_select_related = ("project",)
    search_fields = ("^project__code", "^project__titre")
    list_filter = ("project__is_archived",)
    ordering = ("-project__code",)
    readonly_fields = ("total_live", "created_at", "updated_at")
    inlines = (FinancementDocumentInline,)
    # Three-dot row menu: Modifier + Voir archive
    actions_row = ["modifier_financement_row", "voir_archive"]
    actions_list = ["voir_archives"]

    class Media:
        js = (
            "projects/js/financement_total.js",
            "projects/js/changelist_row_detail.js",
        )

    fieldsets = (
        (
            "Projet",
            {
                "fields": ("project",),
                "description": (
                    "Choisissez le projet (A2601, A2602, …). "
                    "Un seul financement par projet : s'il existe déjà, "
                    "FP, CMT et Total se chargent automatiquement (Total issu du CPC si importé)."
                ),
            },
        ),
        (
            "Sources de financement",
            {
                "fields": ("fonds_propres_fp", "credit_moyen_terme_cmt", "total_live"),
                "description": (
                    "FP et CMT sont indépendants du Total. "
                    "Le Total investissement se charge depuis le financement enregistré "
                    "(ligne IV du CPC Excel si disponible)."
                ),
            },
        ),
        ("Historique", {"fields": ("created_at", "updated_at")}),
    )

    def get_fieldsets(self, request, obj=None):
        if obj is None:
            return self.fieldsets[:-1]
        return self.fieldsets

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return self.readonly_fields + ("project",)
        return self.readonly_fields

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        project_id = request.GET.get("project")
        if project_id and Project.objects.filter(pk=project_id).exists():
            initial["project"] = project_id
        return initial

    def add_view(self, request, form_url="", extra_context=None):
        # Deep-link ?project=… with an existing financement opens the edit page.
        if request.method == "GET":
            project_id = request.GET.get("project")
            if project_id:
                existing = StructureFinancement.objects.filter(project_id=project_id).first()
                if existing is not None:
                    messages.info(
                        request,
                        f"Le projet a déjà un financement — modification de {existing.project.code}.",
                    )
                    return redirect(
                        reverse(
                            "admin:projects_structurefinancement_change",
                            args=[existing.pk],
                        )
                    )
        return super().add_view(request, form_url, extra_context)

    @admin.display(description="Total investissement (DH)")
    def total_live(self, obj):
        value = obj.investissement_total if obj and obj.pk else 0
        return format_html(
            '<span id="id_investissement_total_live" class="js-investissement-total-live font-semibold text-lg">{}</span>',
            f"{value:,.2f}".replace(",", " ").replace(".", ","),
        )

    def get_actions(self, request):
        return {}

    @admin.display(description="Code projet", ordering="project__code")
    def project_code(self, obj):
        return self._fiche_link(obj.project, obj.project.code)

    @admin.display(description="Titre projet", ordering="project__titre")
    def project_titre(self, obj):
        return self._fiche_link(obj.project, obj.project.titre)

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-row",
        permissions=["change"],
    )
    def modifier_financement_row(self, request, object_id):
        return self.modifier_row_change(request, object_id)


class PlanningExecutionAdminForm(forms.ModelForm):
    """Un seul planning par projet : réenregistrement met à jour la fiche existante."""

    class Meta:
        model = PlanningExecution
        fields = "__all__"

    def validate_unique(self):
        exclude = self._get_validation_exclusions()
        if not self.instance.pk:
            exclude.add("project")
        try:
            self.instance.validate_unique(exclude=exclude)
        except ValidationError as error:
            self._update_errors(error)

    def save(self, commit=True):
        if not self.instance.pk:
            existing = PlanningExecution.objects.filter(
                project=self.cleaned_data["project"]
            ).first()
            if existing is not None:
                self.instance = existing
                if commit:
                    existing.save()
                    self._save_m2m()
                else:
                    self.save_m2m = self._save_m2m
                return existing
        return super().save(commit=commit)


@admin.register(PlanningExecution)
class PlanningExecutionAdmin(
    FirstLetterSearchMixin,
    AdminNotifyOnSaveMixin,
    ProjectFicheListLinkMixin,
    RebindInlinesToSavedParentMixin,
    ProjectArchiveRowMixin,
    SimpleSaveMixin,
    ModelAdmin,
):
    form = PlanningExecutionAdminForm
    notify_label = "Planning d'exécution"
    fiche_tab = "planning"
    actions = None
    autocomplete_fields = ("project",)
    list_display = ("project_code", "project_titre", "phases_count", "updated_at")
    list_display_links = None
    list_per_page = 10
    show_full_result_count = False
    list_select_related = ("project",)
    search_fields = ("^project__code", "^project__titre")
    list_filter = ("project__is_archived",)
    ordering = ("-project__code",)
    readonly_fields = ()
    inlines = (PlanningDocumentInline,)
    # Three-dot row menu: Modifier + Voir archive
    actions_row = ["modifier_planning_row", "voir_archive"]
    actions_list = ["voir_archives"]
    change_form_show_cancel_button = True

    class Media:
        js = ("projects/js/changelist_row_detail.js",)

    fieldsets = (
        (
            "Projet",
            {
                "fields": ("project",),
                "description": (
                    "Choisissez le projet, puis ajoutez les PDF par phase "
                    "(études, viabilisation, réception) — plusieurs PDF possibles."
                ),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return ("project",)
        return ()

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        project_id = request.GET.get("project")
        if project_id and Project.objects.filter(pk=project_id).exists():
            initial["project"] = project_id
        return initial

    def add_view(self, request, form_url="", extra_context=None):
        if request.method == "GET":
            project_id = request.GET.get("project")
            if project_id:
                existing = PlanningExecution.objects.filter(project_id=project_id).first()
                if existing is not None:
                    messages.info(
                        request,
                        f"Le projet a déjà un planning — modification de {existing.project.code}.",
                    )
                    return redirect(
                        reverse(
                            "admin:projects_planningexecution_change",
                            args=[existing.pk],
                        )
                    )
        return super().add_view(request, form_url, extra_context)

    def get_actions(self, request):
        return {}

    @admin.display(description="Code projet", ordering="project__code")
    def project_code(self, obj):
        return self._fiche_link(obj.project, obj.project.code)

    @admin.display(description="Titre projet", ordering="project__titre")
    def project_titre(self, obj):
        return self._fiche_link(obj.project, obj.project.titre)

    @admin.display(description="PDFs")
    def phases_count(self, obj):
        return obj.documents.count()

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-row",
        permissions=["change"],
    )
    def modifier_planning_row(self, request, object_id):
        return self.modifier_row_change(request, object_id)


class AnnexeDossierAdminForm(forms.ModelForm):
    """Un seul dossier annexes par projet."""

    class Meta:
        model = AnnexeDossier
        fields = "__all__"

    def validate_unique(self):
        exclude = self._get_validation_exclusions()
        if not self.instance.pk:
            exclude.add("project")
        try:
            self.instance.validate_unique(exclude=exclude)
        except ValidationError as error:
            self._update_errors(error)

    def save(self, commit=True):
        if not self.instance.pk:
            existing = AnnexeDossier.objects.filter(
                project=self.cleaned_data["project"]
            ).first()
            if existing is not None:
                self.instance = existing
                if commit:
                    existing.save()
                    self._save_m2m()
                else:
                    self.save_m2m = self._save_m2m
                return existing
        return super().save(commit=commit)


@admin.register(AnnexeDossier)
class AnnexeDossierAdmin(
    FirstLetterSearchMixin,
    AdminNotifyOnSaveMixin,
    ProjectFicheListLinkMixin,
    RebindInlinesToSavedParentMixin,
    ProjectArchiveRowMixin,
    SimpleSaveMixin,
    ModelAdmin,
):
    form = AnnexeDossierAdminForm
    notify_label = "Annexes"
    fiche_tab = "annexes"
    actions = None
    autocomplete_fields = ("project",)
    list_display = ("project_code", "project_titre", "docs_count", "updated_at")
    list_display_links = None
    list_per_page = 10
    show_full_result_count = False
    list_select_related = ("project",)
    search_fields = ("^project__code", "^project__titre")
    list_filter = ("project__is_archived",)
    ordering = ("-project__code",)
    inlines = (AnnexeDocumentInline,)
    actions_row = ["modifier_annexe_row", "voir_archive"]
    actions_list = ["voir_archives"]
    change_form_show_cancel_button = True

    class Media:
        js = ("projects/js/changelist_row_detail.js",)

    fieldsets = (
        (
            "Projet",
            {
                "fields": ("project",),
                "description": (
                    "Choisissez le projet, puis ajoutez les pièces jointes "
                    "(PDF, image, Word ou DWG — certificat ANCFCC, plans, "
                    "attestations, cahier des charges)."
                ),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return ("project",)
        return ()

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        project_id = request.GET.get("project")
        if project_id and Project.objects.filter(pk=project_id).exists():
            initial["project"] = project_id
        return initial

    def add_view(self, request, form_url="", extra_context=None):
        if request.method == "GET":
            project_id = request.GET.get("project")
            if project_id:
                existing = AnnexeDossier.objects.filter(project_id=project_id).first()
                if existing is not None:
                    messages.info(
                        request,
                        f"Le projet a déjà des annexes — modification de {existing.project.code}.",
                    )
                    return redirect(
                        reverse(
                            "admin:projects_annexedossier_change",
                            args=[existing.pk],
                        )
                    )
        return super().add_view(request, form_url, extra_context)

    def get_actions(self, request):
        return {}

    @admin.display(description="Code projet", ordering="project__code")
    def project_code(self, obj):
        return self._fiche_link(obj.project, obj.project.code)

    @admin.display(description="Titre projet", ordering="project__titre")
    def project_titre(self, obj):
        return self._fiche_link(obj.project, obj.project.titre)

    @admin.display(description="Fichiers")
    def docs_count(self, obj):
        return obj.documents.count()

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-row",
        permissions=["change"],
    )
    def modifier_annexe_row(self, request, object_id):
        return self.modifier_row_change(request, object_id)


def _project_one_to_one_form(model_cls):
    """Admin form: one dossier per project (re-save updates the existing row)."""

    class ProjectOneToOneAdminForm(forms.ModelForm):
        class Meta:
            model = model_cls
            fields = "__all__"

        def validate_unique(self):
            exclude = self._get_validation_exclusions()
            if not self.instance.pk:
                exclude.add("project")
            try:
                self.instance.validate_unique(exclude=exclude)
            except ValidationError as error:
                self._update_errors(error)

        def save(self, commit=True):
            if not self.instance.pk:
                existing = model_cls.objects.filter(
                    project=self.cleaned_data["project"]
                ).first()
                if existing is not None:
                    for name, value in self.cleaned_data.items():
                        if name == "project":
                            continue
                        setattr(existing, name, value)
                    self.instance = existing
                    if commit:
                        existing.save()
                        self._save_m2m()
                    else:
                        self.save_m2m = self._save_m2m
                    return existing
            return super().save(commit=commit)

    ProjectOneToOneAdminForm.__name__ = f"{model_cls.__name__}AdminForm"
    return ProjectOneToOneAdminForm


def _dossier_file_inline(document_model, plural_label):
    """Tabular inline: optional file rows for a project dossier."""

    class DossierFileAdminForm(forms.ModelForm):
        class Meta:
            model = document_model
            fields = ("fichier",)

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.fields["fichier"].required = False

        def has_changed(self):
            if self.instance.pk:
                return super().has_changed()
            return bool(self.files.get(self.add_prefix("fichier")))

    class DossierFileInline(TabularInline):
        model = document_model
        form = DossierFileAdminForm
        extra = 1
        fields = ("fichier",)
        verbose_name = "Fichier"
        verbose_name_plural = plural_label
        tab = True

    DossierFileAdminForm.__name__ = f"{document_model.__name__}AdminForm"
    DossierFileInline.__name__ = f"{document_model.__name__}Inline"
    return DossierFileInline


class ProjectLinkedDossierAdmin(
    FirstLetterSearchMixin,
    AdminNotifyOnSaveMixin,
    ProjectFicheListLinkMixin,
    RebindInlinesToSavedParentMixin,
    ProjectArchiveRowMixin,
    SimpleSaveMixin,
    ModelAdmin,
):
    """Shared admin for OneToOne project dossiers (approvisionnement, matériaux, inventaire)."""

    actions = None
    autocomplete_fields = ("project",)
    list_display = ("project_code", "project_titre", "files_count", "updated_at")
    list_display_links = None
    list_per_page = 10
    show_full_result_count = False
    list_select_related = ("project",)
    search_fields = ("^project__code", "^project__titre")
    list_filter = ("project__is_archived",)
    ordering = ("-project__code",)
    actions_row = ["modifier_row", "voir_archive"]
    actions_list = ["voir_archives"]
    change_form_show_cancel_button = True
    dossier_description = "Choisissez le projet, puis ajoutez les fichiers."

    class Media:
        js = ("projects/js/changelist_row_detail.js",)

    def get_fieldsets(self, request, obj=None):
        return (
            (
                "Projet",
                {
                    "fields": ("project",),
                    "description": self.dossier_description,
                },
            ),
        )

    def get_readonly_fields(self, request, obj=None):
        if obj is not None:
            return ("project",)
        return ()

    def get_changeform_initial_data(self, request):
        initial = super().get_changeform_initial_data(request)
        project_id = request.GET.get("project")
        if project_id and Project.objects.filter(pk=project_id).exists():
            initial["project"] = project_id
        return initial

    def add_view(self, request, form_url="", extra_context=None):
        if request.method == "GET":
            project_id = request.GET.get("project")
            if project_id:
                existing = self.model.objects.filter(project_id=project_id).first()
                if existing is not None:
                    messages.info(
                        request,
                        f"Le projet a déjà une fiche — modification de {existing.project.code}.",
                    )
                    return redirect(
                        reverse(
                            f"admin:{self.opts.app_label}_{self.opts.model_name}_change",
                            args=[existing.pk],
                        )
                    )
        return super().add_view(request, form_url, extra_context)

    def get_actions(self, request):
        return {}

    @admin.display(description="Code projet", ordering="project__code")
    def project_code(self, obj):
        return self._fiche_link(obj.project, obj.project.code)

    @admin.display(description="Titre projet", ordering="project__titre")
    def project_titre(self, obj):
        return self._fiche_link(obj.project, obj.project.titre)

    @admin.display(description="Fichiers")
    def files_count(self, obj):
        return obj.documents.count()

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-row",
        permissions=["change"],
    )
    def modifier_row(self, request, object_id):
        return self.modifier_row_change(request, object_id)


@admin.register(PlanningApprovisionnement)
class PlanningApprovisionnementAdmin(ProjectLinkedDossierAdmin):
    form = _project_one_to_one_form(PlanningApprovisionnement)
    notify_label = "Planning d'approvisionnement"
    inlines = (
        _dossier_file_inline(ApprovisionnementDocument, "Fichiers approvisionnement"),
    )
    dossier_description = (
        "Choisissez le projet, puis ajoutez les fichiers d'approvisionnement."
    )


@admin.register(PlanningMateriel)
class PlanningMaterielAdmin(ProjectLinkedDossierAdmin):
    form = _project_one_to_one_form(PlanningMateriel)
    notify_label = "Planning matériel"
    inlines = (
        _dossier_file_inline(MaterielDocument, "Fichiers planning matériel"),
    )
    dossier_description = (
        "Choisissez le projet, puis ajoutez les fichiers du planning matériel."
    )


@admin.register(MateriauxDossier)
class MateriauxDossierAdmin(ProjectLinkedDossierAdmin):
    form = _project_one_to_one_form(MateriauxDossier)
    notify_label = "Matériaux"
    inlines = (_dossier_file_inline(MateriauxDocument, "Fichiers matériaux"),)
    dossier_description = "Choisissez le projet, puis ajoutez les fichiers matériaux."


@admin.register(InventaireDossier)
class InventaireDossierAdmin(ProjectLinkedDossierAdmin):
    notify_label = "Inventaire"
    form = _project_one_to_one_form(InventaireDossier)
    inlines = (_dossier_file_inline(InventaireDocument, "Fichiers inventaire"),)
    dossier_description = "Choisissez le projet, puis ajoutez les fichiers d'inventaire."


class UnfoldMultipleFileWidget(UnfoldAdminFileFieldWidget):
    """Unfold file widget that allows selecting several files."""

    allow_multiple_selected = True


class MultipleDwgField(forms.FileField):
    """Accept several uploaded files from one multi-select input."""

    def clean(self, data, initial=None):
        if not data:
            if self.required:
                return super().clean(data, initial)
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        result = []
        for item in data:
            result.append(super().clean(item, initial))
        return result


class PlanAutocadDocumentAdminForm(forms.ModelForm):
    """New row: multi DWG select. Existing row: single file (replace/delete)."""

    class Meta:
        model = PlanAutocadDocument
        fields = ("fichier",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        accept = {
            "accept": ".dwg,application/acad,image/vnd.dwg",
        }
        if self.instance.pk:
            self.fields["fichier"] = forms.FileField(
                label="Fichier DWG",
                required=False,
                widget=UnfoldAdminFileFieldWidget(attrs=accept),
            )
        else:
            self.fields["fichier"] = MultipleDwgField(
                label="Fichiers DWG",
                required=False,
                widget=UnfoldMultipleFileWidget(attrs=accept),
                help_text="Plusieurs fichiers : Ctrl+clic ou Maj+clic.",
            )

    def _get_validation_exclusions(self):
        exclude = super()._get_validation_exclusions()
        # cleaned fichier may be a list — do not run model FileField validators on it.
        if not self.instance.pk:
            exclude.add("fichier")
        return exclude

    def _post_clean(self):
        files = None
        if (
            not self.instance.pk
            and hasattr(self, "cleaned_data")
            and isinstance(self.cleaned_data.get("fichier"), (list, tuple))
        ):
            files = self.cleaned_data["fichier"]
            # construct_instance needs a single value (or none), not a list.
            self.cleaned_data["fichier"] = None
        super()._post_clean()
        if files is not None:
            self.cleaned_data["fichier"] = files


class PlanAutocadDocumentInline(TabularInline):
    model = PlanAutocadDocument
    form = PlanAutocadDocumentAdminForm
    extra = 1
    fields = ("fichier",)
    verbose_name = "Plan DWG"
    verbose_name_plural = "Plans AutoCAD (.dwg)"
    tab = True
    show_title = False
    can_delete = True


class PlanAutocadDossierAdminForm(_project_one_to_one_form(PlanAutocadDossier)):
    """Block creating a second dossier for the same project — show a clear message."""

    def clean_project(self):
        project = self.cleaned_data.get("project")
        if project is None:
            return project
        if self.instance.pk:
            return project
        existing = PlanAutocadDossier.objects.filter(project=project).first()
        if existing is not None:
            raise ValidationError(
                "Ce projet a déjà des plans AutoCAD. "
                "Ouvrez la fiche existante (Modifier) pour ajouter ou supprimer des fichiers."
            )
        return project

    def save(self, commit=True):
        # Do not silently upsert: duplicates are rejected in clean_project.
        return forms.ModelForm.save(self, commit=commit)


@admin.register(PlanAutocadDossier)
class PlanAutocadDossierAdmin(ProjectLinkedDossierAdmin):
    form = PlanAutocadDossierAdminForm
    # Filtered select (not autocomplete) so projects that already have DWG are hidden on add.
    autocomplete_fields = ()
    notify_label = "Plans AutoCAD"
    fiche_tab = "autocad"
    change_list_template = "admin/projects/planautocaddossier/change_list.html"
    inlines = (PlanAutocadDocumentInline,)
    actions_row = ["modifier_row", "supprimer_row", "voir_archive"]
    dossier_description = (
        "Choisissez un projet sans plans AutoCAD, puis ajoutez un ou plusieurs "
        "fichiers .dwg (Ctrl ou Maj). Si le projet a déjà des plans, un message "
        "vous redirige vers la fiche existante."
    )

    class Media:
        js = (
            "projects/js/changelist_row_detail.js",
            "projects/js/plan_autocad_multi.js",
            "projects/js/plan_autocad_delete_dialog.js",
            "projects/js/plan_autocad_form_spa.js",
        )

    def _existing_for_project(self, project_id):
        if not project_id:
            return None
        return (
            self.model.objects.select_related("project")
            .filter(project_id=project_id)
            .first()
        )

    def _redirect_existing(self, request, existing):
        msg = (
            f"Ce projet a déjà des plans AutoCAD ({existing.project.code}) — "
            f"ouverture de la fiche existante."
        )
        change_url = (
            reverse(
                f"admin:{self.opts.app_label}_{self.opts.model_name}_change",
                args=[existing.pk],
            )
            + "#documents"
        )
        if (
            request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or "application/json" in (request.headers.get("Accept") or "")
        ):
            return JsonResponse(
                {
                    "ok": False,
                    "already_exists": True,
                    "message": msg,
                    "redirect": change_url,
                    "id": str(existing.pk),
                }
            )
        messages.warning(request, msg)
        return redirect(change_url)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        # On add: only offer projects that do not already have a dossier.
        if db_field.name == "project" and "/add" in (request.path or ""):
            kwargs["queryset"] = Project.objects.filter(
                plan_autocad_dossier__isnull=True
            ).order_by("-code")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def add_view(self, request, form_url="", extra_context=None):
        project_id = None
        if request.method == "GET":
            project_id = request.GET.get("project")
        elif request.method == "POST":
            project_id = request.POST.get("project")

        existing = self._existing_for_project(project_id)
        if existing is not None:
            return self._redirect_existing(request, existing)

        return super(ProjectLinkedDossierAdmin, self).add_view(
            request, form_url, extra_context
        )

    @action(
        description="Modifier",
        icon="edit",
        variant=ActionVariant.PRIMARY,
        url_path="modifier-row",
        permissions=["change"],
    )
    def modifier_row(self, request, object_id):
        return self.modifier_row_change(request, object_id, "#documents")

    def _wants_json(self, request) -> bool:
        return (
            request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or "application/json" in (request.headers.get("Accept") or "")
        )

    def _changelist_path(self) -> str:
        opts = self.opts
        return reverse(f"admin:{opts.app_label}_{opts.model_name}_changelist")

    def response_add(self, request, obj, post_url_continue=None):
        self._send_admin_notify(request, obj, created=True)
        msg = f"Plans AutoCAD de {obj.project.code} enregistrés."
        if self._wants_json(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": msg,
                    "redirect": self._changelist_path(),
                    "id": str(obj.pk),
                }
            )
        messages.success(request, msg)
        return redirect(self._changelist_path())

    def response_change(self, request, obj):
        self._send_admin_notify(request, obj, created=False)
        msg = f"Plans AutoCAD de {obj.project.code} mis à jour."
        if self._wants_json(request):
            return JsonResponse(
                {
                    "ok": True,
                    "message": msg,
                    "redirect": self._changelist_path(),
                    "id": str(obj.pk),
                }
            )
        messages.success(request, msg)
        return redirect(self._changelist_path())

    @action(
        description="Supprimer",
        icon="delete",
        variant=ActionVariant.DANGER,
        url_path="supprimer-row",
        permissions=["delete"],
    )
    def supprimer_row(self, request, object_id):
        """Same pattern as users.quick_delete: AJAX → JSON, else redirect."""
        changelist = self._changelist_path()
        obj = self.get_object(request, object_id)
        wants_json = self._wants_json(request)

        def _json(ok, message, status=200):
            return JsonResponse(
                {"ok": ok, "message": message, "id": str(object_id)},
                status=status,
            )

        if obj is None:
            msg = "Enregistrement introuvable."
            if wants_json:
                return _json(False, msg, status=404)
            messages.error(request, msg)
            return redirect(changelist)

        if request.method != "POST":
            if wants_json:
                return _json(False, "Méthode non autorisée.", status=405)
            return redirect(changelist)

        if not self.has_delete_permission(request, obj):
            msg = "Permission refusée."
            if wants_json:
                return _json(False, msg, status=403)
            messages.error(request, msg)
            return redirect(changelist)

        project_code = obj.project.code
        try:
            for doc in obj.documents.all():
                if doc.fichier:
                    doc.fichier.delete(save=False)
            obj.delete()
        except Exception as exc:  # noqa: BLE001
            msg = f"Impossible de supprimer : {exc}"
            if wants_json:
                return _json(False, msg, status=400)
            messages.error(request, msg)
            return redirect(changelist)

        msg = f"Plans AutoCAD de {project_code} supprimés."
        if wants_json:
            return _json(True, msg)
        messages.success(request, msg)
        return redirect(changelist)

    @staticmethod
    def _collect_dwg_uploads(request, formset):
        """Read every selected .dwg from request.FILES (multi-select safe)."""
        uploads = []
        seen = set()
        for inline_form in formset.forms:
            if inline_form.instance.pk:
                continue
            field_name = inline_form.add_prefix("fichier")
            for uploaded in request.FILES.getlist(field_name):
                key = (uploaded.name, getattr(uploaded, "size", None))
                if key in seen:
                    continue
                seen.add(key)
                uploads.append(uploaded)
        return uploads

    def save_formset(self, request, form, formset, change):
        if formset.model is not PlanAutocadDocument:
            return super().save_formset(request, form, formset, change)

        # Admin construct_change_message expects these after save_formset.
        formset.new_objects = []
        formset.changed_objects = []
        formset.deleted_objects = []

        # All newly selected files (may be many under the same input name).
        new_uploads = self._collect_dwg_uploads(request, formset)

        # Handle deletions + updates of existing rows only — never let
        # formset.save() create a single row from a multi-file list.
        for inline_form in formset.forms:
            if not hasattr(inline_form, "cleaned_data") or not inline_form.cleaned_data:
                continue
            instance = inline_form.instance
            if inline_form.cleaned_data.get("DELETE"):
                if instance.pk:
                    formset.deleted_objects.append(instance)
                    instance.delete()
                continue
            if not instance.pk:
                continue
            files = inline_form.cleaned_data.get("fichier")
            instance.dossier = form.instance
            changed_fields = []
            if files is False:
                if instance.fichier:
                    instance.fichier.delete(save=False)
                instance.fichier = None
                instance.save()
                changed_fields.append("fichier")
            elif files and not isinstance(files, (list, tuple)):
                instance.fichier = files
                instance.save()
                changed_fields.append("fichier")
            if changed_fields:
                formset.changed_objects.append((instance, changed_fields))

        for uploaded_file in new_uploads:
            name = (getattr(uploaded_file, "name", "") or "").lower()
            if not name.endswith(".dwg"):
                messages.warning(
                    request,
                    f"Fichier ignoré (DWG requis) : {uploaded_file.name}",
                )
                continue
            if hasattr(uploaded_file, "seek"):
                try:
                    uploaded_file.seek(0)
                except Exception:  # noqa: BLE001
                    pass
            obj = PlanAutocadDocument.objects.create(
                dossier=form.instance,
                fichier=uploaded_file,
            )
            formset.new_objects.append(obj)

        created = len(formset.new_objects)
        if created:
            messages.success(request, f"{created} plan(s) AutoCAD ajouté(s).")
