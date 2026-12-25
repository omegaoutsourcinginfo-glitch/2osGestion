import tempfile
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from openpyxl import Workbook

from .cpc_import import extract_total_investissement
from .models import (
    AnnexeDossier,
    Autorisation,
    FinancementDocument,
    Intervenant,
    PlanningDocument,
    PlanningExecution,
    ProgrammeTechnique,
    Project,
    ProjectDocument,
    StructureFinancement,
    TerrainMere,
)


def sample_upload_bytes(filename: str) -> bytes:
    """Minimal magic-byte payloads accepted by FileSignatureValidator."""
    ext = filename.rsplit(".", 1)[-1].lower()
    if ext == "pdf":
        return b"%PDF-1.4\n"
    if ext in {"jpg", "jpeg"}:
        return b"\xff\xd8\xff\xe0\x00\x10JFIF"
    if ext == "png":
        return b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    if ext == "gif":
        return b"GIF89a"
    if ext == "webp":
        return b"RIFF\x00\x00\x00\x00WEBP"
    if ext in {"docx", "xlsx"}:
        return b"PK\x03\x04" + b"\x00" * 8
    if ext in {"doc", "xls"}:
        return b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    if ext == "dwg":
        return b"AC1027"
    return b"content"


def uploaded(filename: str, content: bytes | None = None) -> SimpleUploadedFile:
    return SimpleUploadedFile(filename, content if content is not None else sample_upload_bytes(filename))


def make_cpc_xlsx(total_components=None) -> bytes:
    """Minimal CPC workbook with IV = sum of II + III totals."""
    parts = total_components or {
        "N32": 1_000_000,
        "N49": 200_000,
        "N62": 3_000_000,
        "N67": 50_000,
        "N81": 150_000,
        "N92": 80_000,
        "N93": 70_000,
    }
    wb = Workbook()
    ws = wb.active
    ws["B16"] = "DESIGNATION"
    ws["N16"] = "MONTANT TOTAL"
    ws["B32"] = " Total Achat de Terrain"
    ws["N32"] = parts["N32"]
    ws["B49"] = "Total complement des Etudes"
    ws["N49"] = parts["N49"]
    ws["B62"] = " Total  Travaux "
    ws["N62"] = parts["N62"]
    ws["B67"] = " Total Assurance"
    ws["N67"] = parts["N67"]
    ws["B81"] = " Total Frais Divers de Gestion "
    ws["N81"] = parts["N81"]
    ws["B92"] = "Total Equipements"
    ws["N92"] = parts["N92"]
    ws["B93"] = "III-6/ Divers et Imprevu  (3% du CA) "
    ws["N93"] = parts["N93"]
    ws["B94"] = (
        "IV- Total Charge de Production (III1+III2+III3+III4+III5+III6)+II "
    )
    ws["N94"] = "=N32+(N49+N62+N67+N81+N92+N93)"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()

FIELDS = dict(
    prefecture="Rabat",
    commune="Agdal",
    titre="Lotissement",
    consistance_globale="x",
    situation_localisation="x",
    voie_acces="x",
    emprise_servitudes="x",
    statut_actuel="INSTRUCTION",
)

EMPTY_INLINES = {
    "terrain_mere-TOTAL_FORMS": "1",
    "terrain_mere-INITIAL_FORMS": "0",
    "autorisation-TOTAL_FORMS": "1",
    "autorisation-INITIAL_FORMS": "0",
    "Project_intervenants-TOTAL_FORMS": "0",
    "Project_intervenants-INITIAL_FORMS": "0",
    "documents-TOTAL_FORMS": "0",
    "documents-INITIAL_FORMS": "0",
    "images-TOTAL_FORMS": "0",
    "images-INITIAL_FORMS": "0",
    # CPC / Investissement tab (StructureFinancementInline)
    "structure_financement-TOTAL_FORMS": "1",
    "structure_financement-INITIAL_FORMS": "0",
}

EMPTY_FINANCE_DOCS = {
    "documents-TOTAL_FORMS": "0",
    "documents-INITIAL_FORMS": "0",
}

EMPTY_PLANNING_DOCS = {
    "documents-TOTAL_FORMS": "0",
    "documents-INITIAL_FORMS": "0",
}


class ProjectCodeTests(TestCase):
    def test_codes_increment_and_roll_over_letter(self):
        first = Project.objects.create(**FIELDS)
        second = Project.objects.create(**FIELDS)
        yy = first.code[1:3]
        self.assertEqual(first.code, f"A{yy}01")
        self.assertEqual(second.code, f"A{yy}02")

        Project.objects.create(code=f"A{yy}99", **FIELDS)
        self.assertEqual(Project.objects.create(**FIELDS).code, f"B{yy}01")

    def test_statut_defaults_to_instruction(self):
        fields = {k: v for k, v in FIELDS.items() if k != "statut_actuel"}
        project = Project.objects.create(**fields)
        self.assertEqual(project.get_statut_actuel_display(), "En cours d'instruction")

    def test_section_1_fields(self):
        project = Project.objects.create(**FIELDS, nombre_lots=120)
        autorisation = Autorisation.objects.create(
            project=project, type_permis="AMENAGER", numero_autorisation="12/2026"
        )
        project.refresh_from_db()
        self.assertEqual(project.nombre_lots, 120)
        self.assertEqual(autorisation.get_type_permis_display(), "Permis d'aménager")

    def test_update_keeps_code(self):
        project = Project.objects.create(**FIELDS)
        code = project.code
        project.titre = "Nouveau"
        project.save()
        project.refresh_from_db()
        self.assertEqual(project.code, code)

    def test_one_autorisation_per_project(self):
        project = Project.objects.create(**FIELDS)
        Autorisation.objects.create(project=project, type_permis="LOTIR", numero_autorisation="1")
        with self.assertRaises(IntegrityError):
            Autorisation.objects.create(project=project, type_permis="CONSTRUIRE", numero_autorisation="2")


class ProjectAdminTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            email="a@a.ma", password="pass"
        )
        self.client.force_login(user)

    def test_admin_crud_pages(self):
        project = Project.objects.create(**FIELDS)
        for url in [
            "/admin/projects/project/",
            "/admin/projects/project/add/",
            f"/admin/projects/project/{project.pk}/change/",
            f"/admin/projects/project/{project.pk}/delete/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_add_form_allows_multiple_terrains_mere(self):
        response = self.client.get("/admin/projects/project/add/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        start = html.index('id="terrain_mere-group"')
        end = html.index('id="autorisation-group"')
        chunk = html[start:end]
        self.assertIn("add-row", chunk)
        self.assertIn('name="terrain_mere-MAX_NUM_FORMS" value="1000"', chunk)
        self.assertContains(response, "Titres fonciers")
        self.assertContains(response, "Type de titre")
        self.assertContains(response, "Titre dérivé")

    def test_changeform_hides_header_tous_and_add(self):
        response = self.client.get("/admin/projects/project/add/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, ">Tous</span>")
        self.assertNotContains(response, "addlink")
        self.assertContains(response, 'title="Retour à la liste"')
        self.assertContains(response, ">Retour</span>")

    def test_changeform_hides_extra_save_buttons(self):
        response = self.client.get("/admin/projects/project/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="_save"')
        self.assertNotContains(response, 'name="_continue"')
        self.assertNotContains(response, 'name="_addanother"')

    def test_changelist_keeps_add_button(self):
        response = self.client.get("/admin/projects/project/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "addlink")

    def test_admin_add_project_with_terrain_and_autorisation(self):
        data = {
            **FIELDS,
            **EMPTY_INLINES,
            "terrain_mere-0-titre_foncier_mere": "TF 12345/R",
            "terrain_mere-0-superficie_totale": "15000.50",
            "terrain_mere-0-superficie_unite": "M2",
            "autorisation-0-type_permis": "LOTIR",
            "autorisation-0-numero_autorisation": "123/2026",
        }
        response = self.client.post("/admin/projects/project/add/", data)
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get()
        terrain = project.terrain_mere.get()
        self.assertEqual(terrain.nature, TerrainMere.NatureTitre.MERE)
        self.assertEqual(str(terrain), f"Titre mère TF 12345/R ({project.code})")
        self.assertEqual(terrain.superficie_unite, "M2")
        self.assertEqual(terrain.superficie_affichee, "15000.50 m²")
        self.assertEqual(str(project.autorisation), f"Autorisation de lotir n° 123/2026 ({project.code})")

    def test_sidebar_only_lists_projects(self):
        response = self.client.get("/admin/")
        self.assertContains(response, "/admin/projects/project/")
        self.assertContains(response, "/admin/projects/structurefinancement/")
        self.assertContains(response, "/admin/projects/planningexecution/")
        self.assertNotContains(response, "/admin/projects/terrainmere/")
        self.assertNotContains(response, "/admin/projects/autorisation/")
        self.assertNotContains(response, "/admin/projects/intervenant/")
        self.assertNotContains(response, "/admin/projects/phaseexecution/")

    def test_link_intervenants_from_project_page(self):
        architecte = Intervenant.objects.create(type_intervenant="ARCHITECTE", nom_ou_cabinet="Cabinet Alami")
        igt = Intervenant.objects.create(type_intervenant="IGT", nom_ou_cabinet="Topo Sud")
        data = {
            **FIELDS,
            **EMPTY_INLINES,
            "Project_intervenants-TOTAL_FORMS": "2",
            "Project_intervenants-0-intervenant": architecte.pk,
            "Project_intervenants-1-intervenant": igt.pk,
        }
        response = self.client.post("/admin/projects/project/add/", data)
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get()
        self.assertEqual(set(project.intervenants.all()), {architecte, igt})

        # The same intervenant can work on several projects.
        other = Project.objects.create(**FIELDS)
        other.intervenants.add(architecte)
        self.assertEqual(architecte.projects.count(), 2)

    def test_intervenant_popup_and_search(self):
        Intervenant.objects.create(type_intervenant="BC", nom_ou_cabinet="Bureau Veritas")
        self.assertEqual(self.client.get("/admin/projects/intervenant/add/").status_code, 200)
        response = self.client.get(
            "/admin/autocomplete/",
            {"term": "Veritas", "app_label": "projects", "model_name": "project", "field_name": "intervenants"},
        )
        self.assertContains(response, "Bureau Veritas")

    def test_edit_related_from_project_page(self):
        project = Project.objects.create(**FIELDS)
        terrain = TerrainMere.objects.create(
            project=project,
            titre_foncier_mere="TF 1/R",
            superficie_totale=500,
            superficie_unite="HA",
        )
        autorisation = Autorisation.objects.create(
            project=project, type_permis="CONSTRUIRE", numero_autorisation="45/2026"
        )

        data = {
            **FIELDS,
            "terrain_mere-TOTAL_FORMS": "1",
            "terrain_mere-INITIAL_FORMS": "1",
            "terrain_mere-0-id": terrain.pk,
            "terrain_mere-0-project": project.pk,
            "terrain_mere-0-titre_foncier_mere": "TF 1/R",
            "terrain_mere-0-suffixe": "B",
            "terrain_mere-0-superficie_totale": "1.25",
            "terrain_mere-0-superficie_unite": "HA",
            "autorisation-TOTAL_FORMS": "1",
            "autorisation-INITIAL_FORMS": "1",
            "autorisation-0-id": autorisation.pk,
            "autorisation-0-project": project.pk,
            "autorisation-0-type_permis": "CONSTRUIRE",
            "autorisation-0-numero_autorisation": "45/2026",
            "autorisation-0-date_delivrance": "2026-10-01",
            "Project_intervenants-TOTAL_FORMS": "0",
            "Project_intervenants-INITIAL_FORMS": "0",
            "documents-TOTAL_FORMS": "0",
            "documents-INITIAL_FORMS": "0",
            "images-TOTAL_FORMS": "0",
            "images-INITIAL_FORMS": "0",
            "structure_financement-TOTAL_FORMS": "1",
            "structure_financement-INITIAL_FORMS": "0",
        }
        response = self.client.post(f"/admin/projects/project/{project.pk}/change/", data)
        self.assertEqual(response.status_code, 302)

        terrain.refresh_from_db()
        autorisation.refresh_from_db()
        self.assertEqual(terrain.suffixe, "B")
        self.assertEqual(terrain.superficie_unite, "HA")
        self.assertEqual(terrain.superficie_affichee, "1.25 ha")
        self.assertEqual(str(autorisation.date_delivrance), "2026-10-01")

    def test_admin_add_multiple_terrains_mere(self):
        data = {
            **FIELDS,
            **EMPTY_INLINES,
            "terrain_mere-TOTAL_FORMS": "2",
            "terrain_mere-0-titre_foncier_mere": "TF 100/A",
            "terrain_mere-0-superficie_totale": "1000",
            "terrain_mere-0-superficie_unite": "M2",
            "terrain_mere-1-titre_foncier_mere": "TF 200/B",
            "terrain_mere-1-superficie_totale": "2.50",
            "terrain_mere-1-superficie_unite": "HA",
        }
        response = self.client.post("/admin/projects/project/add/", data)
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get()
        titres = list(
            project.terrain_mere.order_by("id").values_list(
                "titre_foncier_mere", flat=True
            )
        )
        self.assertEqual(titres, ["TF 100/A", "TF 200/B"])

        detail = self.client.get(f"/admin/?projet={project.code}")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "000 m²")
        self.assertContains(detail, "2,50 ha")

        technique = self.client.get(f"/projets/{project.code}/onglet/technique/")
        self.assertEqual(technique.status_code, 200)
        self.assertContains(technique, "TF 100/A")
        self.assertContains(technique, "TF 200/B")

    def test_admin_add_titre_mere_and_titre_derive(self):
        data = {
            **FIELDS,
            **EMPTY_INLINES,
            "terrain_mere-TOTAL_FORMS": "3",
            "terrain_mere-0-nature": "MERE",
            "terrain_mere-0-titre_foncier_mere": "TF 100/A",
            "terrain_mere-0-superficie_totale": "1000",
            "terrain_mere-0-superficie_unite": "M2",
            "terrain_mere-1-nature": "MERE",
            "terrain_mere-1-titre_foncier_mere": "TF 200/B",
            "terrain_mere-1-superficie_totale": "800",
            "terrain_mere-1-superficie_unite": "M2",
            "terrain_mere-2-nature": "DERIVE",
            "terrain_mere-2-titre_foncier_mere": "TF 100/A-12",
            "terrain_mere-2-superficie_totale": "250",
            "terrain_mere-2-superficie_unite": "M2",
        }
        response = self.client.post("/admin/projects/project/add/", data)
        self.assertEqual(response.status_code, 302)
        project = Project.objects.get()
        self.assertEqual(
            list(
                project.terrain_mere.filter(nature="MERE")
                .order_by("id")
                .values_list("titre_foncier_mere", flat=True)
            ),
            ["TF 100/A", "TF 200/B"],
        )
        self.assertEqual(
            list(
                project.terrain_mere.filter(nature="DERIVE").values_list(
                    "titre_foncier_mere", flat=True
                )
            ),
            ["TF 100/A-12"],
        )

        detail = self.client.get(f"/admin/?projet={project.code}")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "000 m²")
        self.assertContains(detail, "800 m²")
        self.assertContains(detail, "250 m²")
        self.assertContains(detail, "Titres dérivés")
        self.assertContains(detail, "TF 100/A-12")

        technique = self.client.get(f"/projets/{project.code}/onglet/technique/")
        self.assertEqual(technique.status_code, 200)
        self.assertContains(technique, "Titres mères")
        self.assertContains(technique, "TF 100/A")
        self.assertContains(technique, "TF 200/B")
        self.assertContains(technique, "Titres dérivés")
        self.assertContains(technique, "TF 100/A-12")

    def test_admin_add_generates_code(self):
        response = self.client.post("/admin/projects/project/add/", {**FIELDS, **EMPTY_INLINES})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(TerrainMere.objects.exists())
        self.assertFalse(Autorisation.objects.exists())
        self.assertFalse(ProgrammeTechnique.objects.exists())
        self.assertRegex(Project.objects.get().code, r"^A\d{2}01$")

    def test_programme_documents_accept_pdf_image_and_word(self):
        for filename in ["voirie.pdf", "voirie.jpg", "voirie.docx", "voirie.dwg"]:
            with self.subTest(filename=filename):
                data = {
                    **FIELDS,
                    **EMPTY_INLINES,
                    "documents-TOTAL_FORMS": "1",
                    "documents-INITIAL_FORMS": "0",
                    "documents-0-kind": ProjectDocument.Kind.VOIRIE_VRD,
                    "documents-0-fichier": uploaded(filename),
                }
                with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
                    response = self.client.post("/admin/projects/project/add/", data)
                    self.assertEqual(response.status_code, 302)
                    project = Project.objects.get()
                    document = project.documents.get()
                    self.assertEqual(document.kind, ProjectDocument.Kind.VOIRIE_VRD)
                    self.assertTrue(document.fichier.name.endswith(filename.rsplit(".", 1)[1]))
                    document.fichier.close()
                    project.delete()

    def test_programme_documents_multiple_per_kind(self):
        data = {
            **FIELDS,
            **EMPTY_INLINES,
            "documents-TOTAL_FORMS": "3",
            "documents-INITIAL_FORMS": "0",
            "documents-0-kind": ProjectDocument.Kind.TELECOM_FIBRE,
            "documents-0-fichier": uploaded("fibre.pdf"),
            "documents-1-kind": ProjectDocument.Kind.AMENAGEMENT_PAYSAGER,
            "documents-1-fichier": uploaded("jardin.png"),
            "documents-2-kind": ProjectDocument.Kind.TELECOM_FIBRE,
            "documents-2-fichier": uploaded("fibre-2.pdf"),
        }
        with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post("/admin/projects/project/add/", data)
            self.assertEqual(response.status_code, 302)
            project = Project.objects.get()
            self.assertEqual(project.documents.count(), 3)
            self.assertEqual(
                project.documents.filter(kind=ProjectDocument.Kind.TELECOM_FIBRE).count(),
                2,
            )

    def test_structure_financement_pages(self):
        project = Project.objects.create(**FIELDS)
        free = Project.objects.create(**FIELDS)
        financement = StructureFinancement.objects.create(project=project, fonds_propres_fp=100)
        for url in [
            "/admin/projects/structurefinancement/",
            "/admin/projects/structurefinancement/add/",
            f"/admin/projects/structurefinancement/{financement.pk}/change/",
            f"/admin/projects/structurefinancement/{financement.pk}/delete/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get("/admin/projects/structurefinancement/"), project.code)
        self.assertContains(self.client.get("/admin/projects/structurefinancement/add/"), free.code)

    def test_cpc_tab_on_project_form(self):
        project = Project.objects.create(**FIELDS)
        response = self.client.get(f"/admin/projects/project/{project.pk}/change/")
        self.assertContains(response, "structure_financement-TOTAL_FORMS")
        self.assertContains(response, "CPC / Investissement")

    def test_structure_financement_total_is_computed(self):
        project = Project.objects.create(**FIELDS)
        data = {
            "project": project.pk,
            "fonds_propres_fp": "4000000.00",
            "credit_moyen_terme_cmt": "6000000.50",
            **EMPTY_FINANCE_DOCS,
        }
        response = self.client.post("/admin/projects/structurefinancement/add/", data)
        self.assertEqual(response.status_code, 302)
        financement = StructureFinancement.objects.get(project=project)
        self.assertEqual(financement.investissement_total, Decimal("10000000.50"))

        financement.credit_moyen_terme_cmt = Decimal("1000000")
        financement.save()
        financement.refresh_from_db()
        self.assertEqual(financement.investissement_total, Decimal("5000000.00"))

    def test_structure_financement_pdf(self):
        project = Project.objects.create(**FIELDS)
        data = {
            "project": project.pk,
            "fonds_propres_fp": "1000",
            "credit_moyen_terme_cmt": "0",
            "documents-TOTAL_FORMS": "2",
            "documents-INITIAL_FORMS": "0",
            "documents-0-fichier": uploaded("bilan.pdf"),
            "documents-1-fichier": uploaded("bilan-2.pdf"),
        }
        with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post("/admin/projects/structurefinancement/add/", data)
            self.assertEqual(response.status_code, 302)
            financement = StructureFinancement.objects.get(project=project)
            self.assertEqual(financement.documents.count(), 2)
            for document in financement.documents.all():
                self.assertTrue(document.fichier.name.startswith("financement/"))
                self.assertTrue(document.fichier.name.endswith(".pdf"))
                document.fichier.close()

    def test_structure_financement_rejects_word(self):
        project = Project.objects.create(**FIELDS)
        data = {
            "project": project.pk,
            "fonds_propres_fp": "0",
            "credit_moyen_terme_cmt": "0",
            "documents-TOTAL_FORMS": "1",
            "documents-INITIAL_FORMS": "0",
            "documents-0-fichier": uploaded("bilan.docx"),
        }
        with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post("/admin/projects/structurefinancement/add/", data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(StructureFinancement.objects.exists())
        self.assertFalse(FinancementDocument.objects.exists())

    def test_one_financement_per_project(self):
        project = Project.objects.create(**FIELDS)
        StructureFinancement.objects.create(
            project=project, fonds_propres_fp=10, credit_moyen_terme_cmt=20
        )
        data = {
            "project": project.pk,
            "fonds_propres_fp": "50",
            "credit_moyen_terme_cmt": "51",
            **EMPTY_FINANCE_DOCS,
        }
        response = self.client.post("/admin/projects/structurefinancement/add/", data)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(StructureFinancement.objects.count(), 1)
        financement = StructureFinancement.objects.get(project=project)
        self.assertEqual(financement.fonds_propres_fp, Decimal("50"))
        self.assertEqual(financement.investissement_total, Decimal("101"))

    def test_add_form_shows_all_projects(self):
        taken = Project.objects.create(**FIELDS)
        free = Project.objects.create(**FIELDS)
        StructureFinancement.objects.create(project=taken)
        response = self.client.get("/admin/projects/structurefinancement/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, taken.code)
        self.assertContains(response, free.code)

    def test_edit_existing_financement(self):
        project = Project.objects.create(**FIELDS)
        financement = StructureFinancement.objects.create(
            project=project, fonds_propres_fp=10, credit_moyen_terme_cmt=20
        )
        data = {
            "fonds_propres_fp": "50",
            "credit_moyen_terme_cmt": "51",
            **EMPTY_FINANCE_DOCS,
        }
        response = self.client.post(
            f"/admin/projects/structurefinancement/{financement.pk}/change/", data
        )
        self.assertEqual(response.status_code, 302)
        financement.refresh_from_db()
        self.assertEqual(financement.fonds_propres_fp, Decimal("50"))
        self.assertEqual(financement.investissement_total, Decimal("101"))

    def test_modifier_row_button_on_lists(self):
        project = Project.objects.create(**FIELDS)
        financement = StructureFinancement.objects.create(project=project)
        for url, object_id, action_path in [
            ("/admin/projects/project/", project.pk, "modifier"),
            ("/admin/projects/structurefinancement/", financement.pk, "modifier-row"),
        ]:
            response = self.client.get(url)
            self.assertContains(response, "Modifier")
            self.assertContains(response, f"/{object_id}/{action_path}/")
            self.assertContains(response, "Actions")
            self.assertContains(response, "field-actions_holder")

    def test_project_row_has_three_actions_including_archive(self):
        project = Project.objects.create(**FIELDS)
        response = self.client.get("/admin/projects/project/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Fiche")
        self.assertContains(response, "Modifier")
        self.assertContains(response, "Archiver")
        self.assertContains(response, f"/admin/projects/project/{project.pk}/voir-fiche/")
        self.assertContains(response, f"/admin/projects/project/{project.pk}/modifier/")
        self.assertContains(response, f"/admin/projects/project/{project.pk}/voir-archive/")
        self.assertContains(response, "Archives")

        archive = self.client.get(f"/admin/projects/project/{project.pk}/voir-archive/")
        self.assertEqual(archive.status_code, 302)
        project.refresh_from_db()
        self.assertTrue(project.is_archived)

        # Archived projects leave the default result list (ignore flash messages).
        listing = self.client.get("/admin/projects/project/")
        self.assertNotContains(listing, f'data-detail-url="{project.get_absolute_url()}"')

        archives = self.client.get("/admin/projects/project/?is_archived__exact=1")
        self.assertContains(archives, f'data-detail-url="{project.get_absolute_url()}"')

        restore = self.client.get(f"/admin/projects/project/{project.pk}/voir-archive/")
        self.assertEqual(restore.status_code, 302)
        project.refresh_from_db()
        self.assertFalse(project.is_archived)

    def test_financement_row_three_dot_archive(self):
        project = Project.objects.create(**FIELDS)
        financement = StructureFinancement.objects.create(project=project)
        response = self.client.get("/admin/projects/structurefinancement/")
        self.assertContains(response, "Modifier")
        self.assertContains(response, "Archiver")
        self.assertContains(response, "Archives")
        self.assertContains(
            response,
            f"/admin/projects/structurefinancement/{financement.pk}/modifier-row/",
        )
        self.assertContains(
            response,
            f"/admin/projects/structurefinancement/{financement.pk}/voir-archive/",
        )

        archive = self.client.get(
            f"/admin/projects/structurefinancement/{financement.pk}/voir-archive/"
        )
        self.assertEqual(archive.status_code, 302)
        project.refresh_from_db()
        self.assertTrue(project.is_archived)

        listing = self.client.get("/admin/projects/structurefinancement/")
        self.assertContains(listing, "No results found")

        archives = self.client.get(
            "/admin/projects/structurefinancement/?project__is_archived__exact=1"
        )
        self.assertContains(archives, project.code)

    def test_add_with_project_query_redirects_to_edit(self):
        project = Project.objects.create(**FIELDS)
        financement = StructureFinancement.objects.create(project=project)
        response = self.client.get(
            f"/admin/projects/structurefinancement/add/?project={project.pk}"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            f"/admin/projects/structurefinancement/{financement.pk}/change/",
            response.url,
        )

    def test_add_page_shows_live_total(self):
        Project.objects.create(**FIELDS)
        response = self.client.get("/admin/projects/structurefinancement/add/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "projects/js/financement_total.js")
        self.assertContains(response, "id_investissement_total_live")

    def test_modifier_financement_from_project_page(self):
        project = Project.objects.create(**FIELDS)
        financement = StructureFinancement.objects.create(project=project)
        response = self.client.get(f"/admin/projects/project/{project.pk}/change/")
        self.assertContains(response, "Financement")

        response = self.client.get(
            f"/admin/projects/project/{project.pk}/modifier-financement/"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(
            f"/admin/projects/structurefinancement/{financement.pk}/change/",
            response.url,
        )

    def test_programme_documents_reject_other_files(self):
        for filename in ["virus.exe", "archive.zip"]:
            with self.subTest(filename=filename):
                data = {
                    **FIELDS,
                    **EMPTY_INLINES,
                    "documents-TOTAL_FORMS": "1",
                    "documents-INITIAL_FORMS": "0",
                    "documents-0-kind": ProjectDocument.Kind.VOIRIE_VRD,
                    "documents-0-fichier": SimpleUploadedFile(filename, b"content"),
                }
                with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
                    response = self.client.post("/admin/projects/project/add/", data)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(Project.objects.exists())

    def test_admin_dashboard(self):
        project = Project.objects.create(**FIELDS)
        StructureFinancement.objects.create(
            project=project, fonds_propres_fp=1000, credit_moyen_terme_cmt=2000
        )
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn("Tableau de bord", body)
        self.assertIn("dash-root", body)
        self.assertIn("Projets récents", body)
        self.assertIn("Utilisateurs", body)
        self.assertIn(project.code, body)
        self.assertIn("app.css", body)
        self.assertNotIn("<em>Investissement</em>", body)
        self.assertNotIn("<em>Annexes</em>", body)
        self.assertIn(f"?projet={project.code}", body)
        self.assertNotIn("project-info", body)

    def test_financing_list_hides_pdf_column(self):
        project = Project.objects.create(**FIELDS)
        StructureFinancement.objects.create(project=project)
        response = self.client.get("/admin/projects/structurefinancement/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, project.code)
        self.assertNotContains(response, "Document financement (PDF)")
        self.assertNotContains(response, "FicheModifier")
        self.assertNotContains(response, 'name="_selected_action"')

    def test_project_list_row_links_to_detail(self):
        project = Project.objects.create(**FIELDS)
        response = self.client.get("/admin/projects/project/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, project.get_absolute_url())
        self.assertContains(response, "project-detail-link")
        self.assertContains(response, "changelist_row_detail.js")
        self.assertContains(response, "app.css")
        self.assertContains(response, project.code)
        self.assertContains(response, project.titre)
        self.assertContains(response, "Fiche")
        self.assertContains(response, "Modifier")
        self.assertNotContains(response, "Created at")
        self.assertNotContains(response, "FicheModifier")
        self.assertNotContains(response, 'name="_selected_action"')

        detail = self.client.get(project.get_absolute_url())
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, project.titre)
        self.assertContains(detail, "Description")
        self.assertContains(detail, "project-info")
        self.assertContains(detail, "pi-hero")
        self.assertContains(detail, "pi-sheet")
        self.assertContains(detail, "pi-hero-kpis")
        self.assertNotContains(detail, "pi-nav")
        self.assertContains(detail, "Général")
        self.assertNotContains(detail, "studio-metrics")
        self.assertNotContains(detail, "Projets récents")

    def test_project_detail_shows_only_project_info(self):
        project = Project.objects.create(**FIELDS)
        ProjectDocument.objects.create(
            project=project,
            kind=ProjectDocument.Kind.VOIRIE_VRD,
            fichier=SimpleUploadedFile("voirie.pdf", b"%PDF-1.4"),
        )
        financement = StructureFinancement.objects.create(
            project=project,
            fonds_propres_fp=386,
            credit_moyen_terme_cmt=614,
        )
        FinancementDocument.objects.create(
            financement=financement,
            fichier=SimpleUploadedFile("finance.pdf", b"%PDF-1.4"),
        )
        response = self.client.get(f"/projets/{project.code}/")
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"?projet={project.code}", response.url)

        detail = self.client.get(f"/admin/?projet={project.code}")
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, project.titre)
        self.assertContains(detail, "Description")
        self.assertContains(detail, "Financement")
        self.assertContains(detail, "pi-desc-box")
        self.assertContains(detail, "project-info")
        self.assertContains(detail, "pi-sheet")
        self.assertContains(detail, 'id="general"')
        self.assertContains(detail, 'id="localisation"')
        self.assertContains(detail, 'id="technique"')
        self.assertContains(detail, 'id="financement"')
        self.assertContains(detail, "Localisation")
        self.assertContains(detail, "Technique")
        self.assertNotContains(detail, "data-pi-tabs")
        self.assertNotContains(detail, 'data-tab="general"')
        self.assertContains(detail, 'hx-get="/projets/')
        self.assertContains(detail, 'hx-get="/projets/dashboard/"')
        self.assertContains(detail, "Retour")
        self.assertContains(detail, "Supprimer")
        self.assertContains(detail, f"/admin/projects/project/{project.pk}/delete/")

        # Utilisateur (non Super Admin) must not see / use project delete.
        User = get_user_model()
        staff = User.objects.create_user(
            email="utilisateur-delete-test@demo.2os.local",
            password="pass",
            first_name="U",
            last_name="Tilisateur",
            phone="+212699001122",
            kind=User.UserKind.USER,
        )
        from users.services import apply_role_access

        apply_role_access(staff)
        staff.save()
        self.client.force_login(staff)
        detail_user = self.client.get(f"/admin/?projet={project.code}")
        self.assertEqual(detail_user.status_code, 200)
        self.assertNotContains(detail_user, "Supprimer")
        self.assertNotContains(
            detail_user, f"/admin/projects/project/{project.pk}/delete/"
        )
        delete_page = self.client.get(
            f"/admin/projects/project/{project.pk}/delete/"
        )
        self.assertIn(delete_page.status_code, (403, 302))

        # Restore superuser for the remaining staff-only checks below.
        self.client.force_login(get_user_model().objects.get(email="a@a.ma"))

        home = self.client.get("/projets/dashboard/")
        self.assertEqual(home.status_code, 200)
        self.assertContains(home, 'id="dash-root"')
        self.assertContains(home, "Tableau de bord")
        self.assertContains(home, "Projets récents")

        technique = self.client.get(f"/projets/{project.code}/onglet/technique/")
        self.assertEqual(technique.status_code, 200)
        self.assertContains(technique, "Programme technique")

        fichiers = self.client.get(f"/projets/{project.code}/onglet/fichiers/")
        self.assertEqual(fichiers.status_code, 200)
        self.assertContains(fichiers, "Voirie (VRD)")

        financement_tab = self.client.get(f"/projets/{project.code}/onglet/financement/")
        self.assertEqual(financement_tab.status_code, 200)
        self.assertContains(financement_tab, "Documents financement")
        self.assertContains(financement_tab, "Total investissement")
        self.assertContains(financement_tab, "pi-dist-bar")
        self.assertContains(financement_tab, 'class="pi-dist-fp"')
        self.assertContains(financement_tab, "picture_as_pdf")
        self.assertContains(financement_tab, "annexe-file-row")

        localisation = self.client.get(f"/projets/{project.code}/onglet/localisation/")
        self.assertEqual(localisation.status_code, 200)
        self.assertContains(localisation, "Ouvrir dans Google Maps")
        self.assertContains(localisation, "google.com/maps")

        planning = self.client.get(f"/projets/{project.code}/onglet/planning/")
        self.assertEqual(planning.status_code, 200)
        self.assertContains(planning, "Planning d'exécution")
        self.assertContains(planning, "Non fourni")
        self.assertContains(planning, "Joindre un fichier")
        self.assertContains(planning, 'id="planning"')
        self.assertContains(planning, "Études techniques, géotechniques &amp; Permis")
        self.assertContains(planning, "Travaux de Viabilisation (VRD &amp; Réseaux)")
        self.assertContains(planning, "Réception provisoire &amp; Titres fonciers individuels")

        photos = self.client.get(f"/projets/{project.code}/onglet/photos/")
        self.assertEqual(photos.status_code, 200)
        self.assertContains(photos, 'id="photos"')

        annexes = self.client.get(f"/projets/{project.code}/onglet/annexes/")
        self.assertEqual(annexes.status_code, 200)
        self.assertContains(annexes, 'id="annexes"')
        self.assertContains(annexes, "Éléments complémentaires")
        self.assertContains(annexes, "Certificat de propriété")
        self.assertContains(annexes, "documents fournis")
        self.assertContains(annexes, "Ajouter un document")
        self.assertContains(annexes, "En attente")
        self.assertNotContains(annexes, "Signature et Cachet")
        self.assertNotContains(annexes, "Visa et Validation")
        self.assertContains(detail, "Localisation")
        self.assertContains(detail, "Technique")
        self.assertContains(financement_tab, "open_in_new")
        self.assertContains(financement_tab, "pi-icon-btn")
        self.assertContains(photos, "Aucune photo")
        self.assertNotContains(detail, "Date de début")
        self.assertNotContains(detail, "studio-metrics")
        self.assertNotContains(detail, "Certificat de propriété rÃ©cent (ANCFCC) du Titre Foncier MÃ¨re.")

        annexes_redirect = self.client.get("/admin/annexes/")
        self.assertEqual(annexes_redirect.status_code, 302)
        self.assertIn("/admin/projects/annexedossier/", annexes_redirect.url)

        annexes_list = self.client.get("/admin/projects/annexedossier/")
        self.assertEqual(annexes_list.status_code, 200)
        self.assertContains(annexes_list, "Annexes")

        add_page = self.client.get("/admin/projects/annexedossier/add/")
        self.assertEqual(add_page.status_code, 200)
        self.assertContains(add_page, "documents-TOTAL_FORMS")
        self.assertContains(add_page, "Pièces jointes")
        self.assertContains(add_page, "Certificat de propriété")

    def test_planning_execution_via_sidebar_admin(self):
        project = Project.objects.create(**FIELDS)
        add_page = self.client.get("/admin/projects/planningexecution/add/")
        self.assertEqual(add_page.status_code, 200)
        self.assertContains(add_page, "documents-TOTAL_FORMS")
        self.assertContains(add_page, "PDFs par phase")
        self.assertContains(add_page, "Études techniques")
        self.assertContains(add_page, "Viabilisation")
        self.assertNotContains(add_page, "date_debut")
        self.assertNotContains(add_page, "Date de début")

        data = {
            "project": project.pk,
            **EMPTY_PLANNING_DOCS,
        }
        response = self.client.post("/admin/projects/planningexecution/add/", data)
        self.assertEqual(response.status_code, 302)
        planning = PlanningExecution.objects.get(project=project)
        self.assertEqual(planning.documents.count(), 0)

        list_page = self.client.get("/admin/projects/planningexecution/")
        self.assertContains(list_page, project.code)
        self.assertContains(list_page, "project-detail-link")
        self.assertContains(list_page, f"?projet={project.code}#planning")
        self.assertNotContains(list_page, 'name="_selected_action"')
        self.assertContains(list_page, "Actions")
        self.assertContains(list_page, "field-actions_holder")
        self.assertContains(list_page, "Modifier")
        self.assertContains(list_page, "Archiver")
        self.assertContains(list_page, "Archives")
        self.assertContains(
            list_page,
            f"/admin/projects/planningexecution/{planning.pk}/modifier-row/",
        )
        self.assertContains(
            list_page,
            f"/admin/projects/planningexecution/{planning.pk}/voir-archive/",
        )

        archive = self.client.get(
            f"/admin/projects/planningexecution/{planning.pk}/voir-archive/"
        )
        self.assertEqual(archive.status_code, 302)
        project.refresh_from_db()
        self.assertTrue(project.is_archived)

        # Archived plannings leave the default list (ignore flash messages).
        listing = self.client.get("/admin/projects/planningexecution/")
        self.assertContains(listing, "No results found")

        archives = self.client.get(
            "/admin/projects/planningexecution/?project__is_archived__exact=1"
        )
        self.assertContains(archives, project.code)
        self.assertContains(
            archives,
            f"/admin/projects/planningexecution/{planning.pk}/voir-archive/",
        )

    def test_planning_execution_multiple_pdfs(self):
        project = Project.objects.create(**FIELDS)
        data = {
            "project": project.pk,
            "documents-TOTAL_FORMS": "3",
            "documents-INITIAL_FORMS": "0",
            "documents-0-phase": PlanningDocument.Phase.ETUDES,
            "documents-0-fichier": SimpleUploadedFile("etudes.pdf", b"%PDF-1.4"),
            "documents-1-phase": PlanningDocument.Phase.VIABILISATION,
            "documents-1-fichier": SimpleUploadedFile("viab-a.pdf", b"%PDF-1.4"),
            "documents-2-phase": PlanningDocument.Phase.VIABILISATION,
            "documents-2-fichier": SimpleUploadedFile("viab-b.pdf", b"%PDF-1.4"),
        }
        with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post("/admin/projects/planningexecution/add/", data)
            self.assertEqual(response.status_code, 302)
            planning = PlanningExecution.objects.get(project=project)
            self.assertEqual(planning.documents.count(), 3)
            self.assertEqual(
                planning.documents.filter(phase=PlanningDocument.Phase.VIABILISATION).count(),
                2,
            )

            detail = self.client.get(f"/admin/?projet={project.code}")
            self.assertEqual(detail.status_code, 200)
            self.assertContains(detail, 'hx-get="/projets/')
            self.assertNotContains(detail, "Date de début")

            planning = self.client.get(f"/projets/{project.code}/onglet/planning/")
            self.assertEqual(planning.status_code, 200)
            self.assertContains(planning, "Études techniques, géotechniques &amp; Permis")
            self.assertContains(planning, "Travaux de Viabilisation (VRD &amp; Réseaux)")
            self.assertContains(planning, "etudes")
            self.assertContains(planning, "viab-a")
            self.assertContains(planning, "viab-b")

    def test_planning_add_with_existing_parent_and_pdfs(self):
        """Upsert-on-add must not raise unsaved related object 'planning'."""
        project = Project.objects.create(**FIELDS)
        PlanningExecution.objects.create(project=project)
        data = {
            "project": project.pk,
            "documents-TOTAL_FORMS": "1",
            "documents-INITIAL_FORMS": "0",
            "documents-0-phase": PlanningDocument.Phase.ETUDES,
            "documents-0-fichier": SimpleUploadedFile("etudes.pdf", b"%PDF-1.4"),
        }
        with tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            response = self.client.post("/admin/projects/planningexecution/add/", data)
            self.assertEqual(response.status_code, 302)
            planning = PlanningExecution.objects.get(project=project)
            self.assertEqual(PlanningExecution.objects.filter(project=project).count(), 1)
            self.assertEqual(planning.documents.count(), 1)


class GlobalSearchAutocompleteTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_superuser(
            email="s@test.com", password="pass"
        )
        self.client.force_login(self.user)
        fields = {**FIELDS, "titre": "Domaine Search Test"}
        self.project = Project.objects.create(**fields)
        StructureFinancement.objects.create(project=self.project, fonds_propres_fp=10)
        PlanningExecution.objects.create(project=self.project)
        AnnexeDossier.objects.create(project=self.project)

    def test_autocomplete_lists_all_sidebar_types(self):
        response = self.client.get("/projets/autocomplete/", {"q": self.project.code})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn('data-kind="project"', body)
        self.assertIn('data-kind="financement"', body)
        self.assertIn('data-kind="planning"', body)
        self.assertIn('data-kind="annexe"', body)
        self.assertIn("Projet", body)
        self.assertIn("Planning financier", body)
        self.assertIn("Annexes", body)
        self.assertIn(self.project.code, body)
        self.assertIn(f"?projet={self.project.code}", body)
        self.assertIn("#financement", body)
        self.assertIn("#planning", body)
        self.assertIn("#annexes", body)

    def test_autocomplete_matches_first_letter_only(self):
        other = Project.objects.create(
            **{**FIELDS, "titre": "Autre Projet Sans D"}
        )
        response = self.client.get("/projets/autocomplete/", {"q": "D"})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn(self.project.code, body)
        self.assertIn("Domaine Search Test", body)
        self.assertNotIn(other.code, body)

    def test_dashboard_recent_filters_by_first_letter(self):
        other = Project.objects.create(
            **{**FIELDS, "titre": "Autre Projet Sans D"}
        )
        response = self.client.get("/projets/dashboard/recent/", {"q": "D"})
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn(self.project.code, body)
        self.assertIn("Domaine Search Test", body)
        self.assertNotIn(other.code, body)
        self.assertNotIn("Autre Projet Sans D", body)


class CpcImportTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_superuser(
            email="cpc@test.com", password="pass"
        )
        self.client.force_login(self.user)

    def test_extract_iv_total_from_excel(self):
        total = extract_total_investissement(make_cpc_xlsx())
        self.assertEqual(total, Decimal("4550000.00"))

    def test_add_form_hides_cpc_import(self):
        Project.objects.create(**FIELDS)
        response = self.client.get("/admin/projects/structurefinancement/add/")
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "cpc_excel")
        self.assertNotContains(response, "CPC — Total investissement")
        self.assertContains(response, "id_investissement_total_live")

    def test_cpc_preview_total_endpoint(self):
        excel = SimpleUploadedFile(
            "cpc.xlsx",
            make_cpc_xlsx(),
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        response = self.client.post(
            "/projets/cpc/preview-total/",
            {"cpc_excel": excel},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["total"], "4550000.00")

    def test_financement_by_project_endpoint(self):
        project = Project.objects.create(**FIELDS)
        empty = self.client.get(
            "/projets/financement/by-project/",
            {"project": project.pk},
        )
        self.assertEqual(empty.status_code, 200)
        empty_payload = empty.json()
        self.assertTrue(empty_payload["ok"])
        self.assertFalse(empty_payload["exists"])
        self.assertEqual(empty_payload["fonds_propres_fp"], "0.00")

        StructureFinancement.objects.create(
            project=project,
            fonds_propres_fp=Decimal("1000.00"),
            credit_moyen_terme_cmt=Decimal("2500.50"),
        )
        filled = self.client.get(
            "/projets/financement/by-project/",
            {"project": project.pk},
        )
        self.assertEqual(filled.status_code, 200)
        payload = filled.json()
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["exists"])
        self.assertEqual(payload["fonds_propres_fp"], "1000.00")
        self.assertEqual(payload["credit_moyen_terme_cmt"], "2500.50")
        self.assertEqual(payload["investissement_total"], "3500.50")


class FileSignatureValidatorTests(TestCase):
    def test_rejects_extension_content_mismatch(self):
        from django.core.exceptions import ValidationError

        from projects.validators import FileSignatureValidator

        validator = FileSignatureValidator(["pdf"])
        fake_pdf = SimpleUploadedFile("fake.pdf", b"not-a-pdf")
        with self.assertRaises(ValidationError):
            validator(fake_pdf)

    def test_accepts_matching_pdf(self):
        from projects.validators import FileSignatureValidator

        validator = FileSignatureValidator(["pdf"])
        validator(uploaded("ok.pdf"))


class ProtectedMediaTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_superuser(
            email="m@test.com", password="pass"
        )
        self.media = tempfile.TemporaryDirectory()
        self.addCleanup(self.media.cleanup)
        self.override = self.settings(MEDIA_ROOT=self.media.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.rel = Path("annexes/2026/01/secret.pdf")
        full = Path(self.media.name) / self.rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(b"%PDF-1.4 secret-doc")

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(f"/media/{self.rel.as_posix()}")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_staff_can_download(self):
        self.client.force_login(self.user)
        response = self.client.get(f"/media/{self.rel.as_posix()}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-1.4 secret-doc")

    def test_path_traversal_rejected(self):
        self.client.force_login(self.user)
        response = self.client.get("/media/../settings.py")
        self.assertEqual(response.status_code, 404)
