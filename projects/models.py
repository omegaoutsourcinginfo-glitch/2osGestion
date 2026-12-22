from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from projects.validators import file_validators


DOCUMENT_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "doc", "docx", "dwg"]
IMAGE_EXTENSIONS = ["jpg", "jpeg", "png", "webp", "gif"]
PDF_EXTENSIONS = ["pdf"]
XLSX_EXTENSIONS = ["xlsx"]
DOSSIER_FILE_EXTENSIONS = ["pdf", "jpg", "jpeg", "png", "doc", "docx", "xlsx", "xls"]
DWG_EXTENSIONS = ["dwg"]


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# kind of an intervenant
class TypeIntervenant(models.TextChoices):
    MO = "MO", "Maître d'ouvrage"
    ARCHITECTE = "ARCHITECTE", "Architecte"
    IGT = "IGT", "Ingénieur topographe (IGT)"
    BET = "BET", "Bureau d'études techniques (BET)"
    BC = "BC", "Bureau de contrôle (BC)"
    LABO = "LABO", "Laboratoire"
    ENTREPRISE = "ENTREPRISE", "Entreprise"
    AUTRE = "AUTRE", "Autre"


# kind of a project status
class StatutProjet(models.TextChoices):
    INSTRUCTION = "INSTRUCTION", "En cours d'instruction"
    EXECUTION = "EXECUTION", "En cours d'exécution"


# kind of a superficie unit
class UniteSuperficie(models.TextChoices):
    M2 = "M2", "m²"
    HA = "HA", "ha"


# kind of a permis
class TypePermis(models.TextChoices):
    AMENAGER = "AMENAGER", "Permis d'aménager"
    CONSTRUIRE = "CONSTRUIRE", "Permis de construire"
    LOTIR = "LOTIR", "Autorisation de lotir"
    MORCELER = "MORCELER", "Autorisation de morceler"
    HABITER = "HABITER", "Permis d'habiter"
    CONFORMITE = "CONFORMITE", "Certificat de conformité"
    AUTRE = "AUTRE", "Autre"


# kind of a project document
class ProjectDocumentKind(models.TextChoices):
    VOIRIE_VRD = "VOIRIE_VRD", "Voirie (VRD)"
    TELECOM_FIBRE = "TELECOM_FIBRE", "Télécom / Fibre"
    RESEAU_TELECOM = "RESEAU_TELECOM", "Réseau de télécom"
    AMENAGEMENT_PAYSAGER = "AMENAGEMENT_PAYSAGER", "Aménagement paysager"
    ESPACE_VERT = "ESPACE_VERT", "Espace vert"
    STEP = "STEP", "STEP"
    FICHE_LOT_PARCELLE = "FICHE_LOT_PARCELLE", "Fiche lot / parcelle"
    ASSAINISSEMENT = "ASSAINISSEMENT", "Assainissement"
    ASSAINISSEMENT_EAUX_USEES = "ASSAINISSEMENT_EAUX_USEES", "Eaux usées"
    ASSAINISSEMENT_EAUX_PLUVIALES = (
        "ASSAINISSEMENT_EAUX_PLUVIALES",
        "Eaux pluviales",
    )

    @classmethod
    def grouped_choices(cls):
        """Select options with Assainissement as an optgroup tree."""
        flat = [
            (cls.VOIRIE_VRD.value, cls.VOIRIE_VRD.label),
            (cls.TELECOM_FIBRE.value, cls.TELECOM_FIBRE.label),
            (cls.RESEAU_TELECOM.value, cls.RESEAU_TELECOM.label),
            (cls.AMENAGEMENT_PAYSAGER.value, cls.AMENAGEMENT_PAYSAGER.label),
            (cls.ESPACE_VERT.value, cls.ESPACE_VERT.label),
            (cls.STEP.value, cls.STEP.label),
            (cls.FICHE_LOT_PARCELLE.value, cls.FICHE_LOT_PARCELLE.label),
        ]
        assainissement = (
            "Assainissement",
            [
                (cls.ASSAINISSEMENT.value, cls.ASSAINISSEMENT.label),
                (cls.ASSAINISSEMENT_EAUX_USEES.value, cls.ASSAINISSEMENT_EAUX_USEES.label),
                (
                    cls.ASSAINISSEMENT_EAUX_PLUVIALES.value,
                    cls.ASSAINISSEMENT_EAUX_PLUVIALES.label,
                ),
            ],
        )
        return [*flat, assainissement]

    @classmethod
    def tree_label(cls, value: str) -> str:
        """Human label with Assainissement parent when needed (fiche / exports)."""
        if value == cls.ASSAINISSEMENT_EAUX_USEES:
            return "Assainissement › Eaux usées"
        if value == cls.ASSAINISSEMENT_EAUX_PLUVIALES:
            return "Assainissement › Eaux pluviales"
        try:
            return cls(value).label
        except ValueError:
            return value


# kind of a planning phase
class PlanningPhase(models.TextChoices):
    ETUDES = "ETUDES", "Études techniques, géotechniques & Permis"
    VIABILISATION = "VIABILISATION", "Travaux de Viabilisation (VRD & Réseaux)"
    RECEPTION = "RECEPTION", "Réception provisoire & Titres fonciers individuels"


# kind of an annexe document
class AnnexeDocumentKind(models.TextChoices):
    CERTIFICAT_PROPRIETE = (
        "CERTIFICAT_PROPRIETE",
        "Certificat de propriété (ANCFCC) — Titre Foncier Mère",
    )
    PLAN_CADASTRAL = (
        "PLAN_CADASTRAL",
        "Plan Cadastral et Calque topographique (IGT)",
    )
    PLAN_ARCHITECTURE = (
        "PLAN_ARCHITECTURE",
        "Plan d'Architecture & Lotissement « Ne Varietur »",
    )
    ATTESTATIONS = (
        "ATTESTATIONS",
        "Attestations concessionnaires (Eaux, Électricité, Télécom)",
    )
    CAHIER_CHARGES = (
        "CAHIER_CHARGES",
        "Cahier des charges et PV de réception",
    )


# model of an intervenant
class Intervenant(TimeStampedModel):
    TypeIntervenant = TypeIntervenant

    type_intervenant = models.CharField(
        max_length=20,
        choices=TypeIntervenant.choices,
        verbose_name="Type d'intervenant",
    )
    precision_autre = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Si Autre, préciser",
        help_text="Obligatoire lorsque le type est « Autre ».",
    )
    nom_ou_cabinet = models.CharField(max_length=255, verbose_name="Nom ou cabinet")
    contact = models.CharField(max_length=255, blank=True, verbose_name="Contact")
    projects: models.QuerySet["Project"]

    class Meta:
        verbose_name = "Intervenant"
        verbose_name_plural = "Intervenants"
        ordering = ["nom_ou_cabinet"]

    def __str__(self) -> str:
        kind = self.get_type_intervenant_display()
        if self.type_intervenant == TypeIntervenant.AUTRE and self.precision_autre:
            kind = self.precision_autre
        return f"{self.nom_ou_cabinet} ({kind})"


# model of a project
class Project(TimeStampedModel):
    StatutProjet = StatutProjet

    code = models.CharField(max_length=5, unique=True, editable=False)
    prefecture = models.CharField(
        max_length=255, blank=True, verbose_name="Préfecture / Province"
    )
    commune = models.CharField(max_length=255, blank=True, verbose_name="Commune")
    titre = models.CharField(max_length=255, verbose_name="Titre du projet")
    consistance_globale = models.TextField(
        blank=True, verbose_name="Consistance du projet"
    )
    nombre_lots = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="Nombre de lots / Unités",
    )
    situation_localisation = models.TextField(
        blank=True, verbose_name="Situation & Localisation"
    )
    voie_acces = models.CharField(
        max_length=255, blank=True, verbose_name="Accès au site"
    )
    emprise_servitudes = models.TextField(blank=True, verbose_name="Servitudes d'urbanisme")
    statut_actuel = models.CharField(
        max_length=20,
        choices=StatutProjet.choices,
        default=StatutProjet.INSTRUCTION,
        verbose_name="Statut actuel du projet",
    )
    is_archived = models.BooleanField(
        default=False,
        verbose_name="Archivé",
        help_text="Les projets archivés sont masqués de la liste principale.",
    )
    intervenants = models.ManyToManyField(
        Intervenant,
        blank=True,
        related_name="projects",
        verbose_name="Intervenants",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects_created",
        verbose_name="Créé par",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="projects_updated",
        verbose_name="Modifié par",
    )
    documents: models.QuerySet["ProjectDocument"]
    images: models.QuerySet["ProjectImage"]

    class Meta:
        verbose_name = "Projet"
        verbose_name_plural = "Projets"
        indexes = [
            models.Index(fields=["statut_actuel"]),
            models.Index(fields=["is_archived"]),
            models.Index(fields=["commune"]),
            models.Index(fields=["created_by"]),
            models.Index(fields=["updated_by"]),
        ]

    def __str__(self) -> str:
        return f"{self.code} - {self.titre}"

    def get_absolute_url(self) -> str:
        from django.urls import reverse

        return f"{reverse('admin:index')}?projet={self.code}"

    @classmethod
    def next_code(cls) -> str:
        yy = timezone.now().strftime("%y")
        # Match the year at positions 1-2 only: "A2627" contains "27" but belongs to 2026.
        last = cls.objects.filter(code__regex=f"^[A-Z]{yy}").order_by("-code").first()

        if last is None:
            return f"A{yy}01"

        letter = last.code[0]
        number = int(last.code[3:]) + 1

        if number > 99:
            if letter >= "Z":
                raise IntegrityError(
                    "Capacité des codes projet atteinte pour cette année (Z99)."
                )
            letter = chr(ord(letter) + 1)
            number = 1

        return f"{letter}{yy}{number:02d}"

    def save(self, *args, **kwargs):
        if self.code:
            return super().save(*args, **kwargs)

        # Two simultaneous saves can compute the same code; the unique constraint catches it.
        for _ in range(5):
            self.code = self.next_code()
            try:
                with transaction.atomic():
                    return super().save(*args, **kwargs)
            except IntegrityError:
                self.code = ""
        raise IntegrityError("Could not generate a unique project code.")


# model of a terrain mère
class TerrainMere(TimeStampedModel):
    UniteSuperficie = UniteSuperficie

    class NatureTitre(models.TextChoices):
        MERE = "MERE", "Titre mère"
        DERIVE = "DERIVE", "Titre dérivé"

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="terrain_mere",
        verbose_name="Projet",
    )
    nature = models.CharField(
        max_length=10,
        choices=NatureTitre.choices,
        default=NatureTitre.MERE,
        verbose_name="Type de titre",
    )
    titre_foncier_mere = models.CharField(
        max_length=100, blank=True, verbose_name="Titre foncier"
    )
    suffixe = models.CharField(max_length=50, blank=True, verbose_name="Suffixe")
    superficie_totale = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        verbose_name="Superficie totale",
    )
    superficie_unite = models.CharField(
        max_length=2,
        choices=UniteSuperficie.choices,
        default=UniteSuperficie.M2,
        blank=True,
        verbose_name="Unité",
    )

    class Meta:
        verbose_name = "Titre foncier"
        verbose_name_plural = "Titres fonciers"
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.get_nature_display()} {self.titre_foncier_mere} ({self.project.code})"

    @property
    def superficie_affichee(self) -> str:
        if self.superficie_totale is None:
            return ""
        return f"{self.superficie_totale} {self.get_superficie_unite_display()}"


# model of an autorisation
class Autorisation(TimeStampedModel):
    TypePermis = TypePermis

    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="autorisation",
        verbose_name="Projet",
    )
    type_permis = models.CharField(
        max_length=20,
        choices=TypePermis.choices,
        blank=True,
        verbose_name="Type de permis",
    )
    precision_autre = models.CharField(
        max_length=255,
        blank=True,
        verbose_name="Si Autre, préciser",
        help_text="Précisez lorsque le type est « Autre ».",
    )
    numero_autorisation = models.CharField(
        max_length=100,
        blank=True,
        verbose_name="Numéro d'autorisation",
    )
    date_delivrance = models.DateField(null=True, blank=True, verbose_name="Date de délivrance")

    class Meta:
        verbose_name = "Permis d'aménagement"
        verbose_name_plural = "Permis d'aménagement"
        ordering = ["-date_delivrance"]

    def __str__(self) -> str:
        kind = self.get_type_permis_display()
        if self.type_permis == TypePermis.AUTRE and self.precision_autre:
            kind = self.precision_autre
        return f"{kind} n° {self.numero_autorisation} ({self.project.code})"


# model of a programme technique
class ProgrammeTechnique(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="programme_technique",
        verbose_name="Projet",
    )
    voirie_vrd = models.BooleanField(default=False, verbose_name="Voirie (VRD)")
    observations = models.TextField(blank=True, verbose_name="Observations")

    class Meta:
        verbose_name = "Programme technique & viabilisation"
        verbose_name_plural = "Programme technique & viabilisation"

    def __str__(self) -> str:
        return f"Programme technique ({self.project.code})"


# model of a project document
class ProjectDocument(TimeStampedModel):
    Kind = ProjectDocumentKind

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Projet",
    )
    kind = models.CharField(
        max_length=32,
        choices=ProjectDocumentKind.choices,
        verbose_name="Type de document",
    )
    fichier = models.FileField(
        upload_to="programme_technique/%Y/%m/",
        validators=file_validators(DOCUMENT_EXTENSIONS),
        verbose_name="Fichier",
        help_text="PDF, image (JPG, PNG), Word (DOC, DOCX) ou AutoCAD (DWG)",
    )

    class Meta:
        verbose_name = "Document technique"
        verbose_name_plural = "Documents techniques"
        ordering = ["kind", "-created_at"]

    def get_kind_tree_display(self) -> str:
        return ProjectDocumentKind.tree_label(self.kind)

    def __str__(self) -> str:
        return self.get_kind_tree_display()


# model of a project image
class ProjectImage(TimeStampedModel):
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="images",
        verbose_name="Projet",
    )
    image = models.ImageField(
        upload_to="projets/images/%Y/%m/",
        validators=file_validators(IMAGE_EXTENSIONS),
        verbose_name="Image",
        help_text="JPG, PNG, WEBP ou GIF — plusieurs images possibles",
    )
    legende = models.CharField(max_length=255, blank=True, verbose_name="Titre")
    ordre = models.PositiveIntegerField(default=0, verbose_name="Ordre")

    class Meta:
        verbose_name = "Image projet"
        verbose_name_plural = "Images projet"
        ordering = ["ordre", "-created_at"]

    def __str__(self) -> str:
        return self.legende or f"Image — {self.project.code}"


# Planning financier: funding sources (FP/CMT) + Total investissement from CPC.
class StructureFinancement(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="structure_financement",
        verbose_name="Projet",
    )
    # Optional CPC workbook; when present, investissement_total comes from ligne IV.
    cpc_excel = models.FileField(
        upload_to="cpc/%Y/%m/",
        blank=True,
        validators=file_validators(XLSX_EXTENSIONS),
        verbose_name="CPC Excel",
        help_text=(
            "Importer le Compte des Produits et Charges (.xlsx). "
            "Le Total investissement (IV) est lu automatiquement."
        ),
    )
    fonds_propres_fp = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="FP : Fonds propres (DH)",
    )
    credit_moyen_terme_cmt = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
        verbose_name="CMT : Crédit moyen terme (DH)",
    )
    # Filled from CPC IV when cpc_excel is set; otherwise FP + CMT on save.
    investissement_total = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=0,
        editable=False,
        validators=[MinValueValidator(0)],
        verbose_name="Total investissement (DH)",
        help_text="Issu de la ligne IV du CPC Excel (II + III1…III6).",
    )
    documents: models.QuerySet["FinancementDocument"]

    class Meta:
        verbose_name = "Planning financier & structure de financement"
        verbose_name_plural = "Planning financier & structure de financement"

    def __str__(self) -> str:
        return f"Financement ({self.project.code})"

    def apply_cpc_total(self, total) -> None:
        """Store CPC ligne-IV amount as Total investissement (call before save)."""
        self.investissement_total = total

    def save(self, *args, **kwargs):
        # CPC file linked → keep the IV total set by apply_cpc_total / admin forms.
        # No CPC file → legacy formula: Total investissement = FP + CMT.
        if not self.cpc_excel:
            self.investissement_total = self.fonds_propres_fp + self.credit_moyen_terme_cmt
        super().save(*args, **kwargs)


# model of a financement document
class FinancementDocument(TimeStampedModel):
    financement = models.ForeignKey(
        StructureFinancement,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Financement",
    )
    fichier = models.FileField(
        upload_to="financement/%Y/%m/",
        validators=file_validators(PDF_EXTENSIONS),
        verbose_name="Document financement (PDF)",
        help_text="PDF uniquement — plusieurs fichiers possibles",
    )

    class Meta:
        verbose_name = "Document financement"
        verbose_name_plural = "Documents financement"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"PDF financement ({self.financement.project.code})"


# model of a planning d'exécution
class PlanningExecution(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="planning_execution",
        verbose_name="Projet",
    )
    documents: models.QuerySet["PlanningDocument"]

    class Meta:
        verbose_name = "Planning d'exécution"
        verbose_name_plural = "Planning d'exécution du projet"

    def __str__(self) -> str:
        return f"Planning d'exécution ({self.project.code})"


# model of a planning document
class PlanningDocument(TimeStampedModel):
    Phase = PlanningPhase

    PHASE_ORDER = {
        PlanningPhase.ETUDES: 1,
        PlanningPhase.VIABILISATION: 2,
        PlanningPhase.RECEPTION: 3,
    }

    planning = models.ForeignKey(
        PlanningExecution,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Planning",
    )
    phase = models.CharField(
        max_length=32,
        choices=PlanningPhase.choices,
        verbose_name="Phase de projet",
    )
    fichier = models.FileField(
        upload_to="planning_execution/%Y/%m/",
        validators=file_validators(PDF_EXTENSIONS),
        verbose_name="PDF",
        help_text="PDF uniquement — plusieurs fichiers possibles par phase",
    )

    class Meta:
        verbose_name = "PDF planning d'exécution"
        verbose_name_plural = "PDFs planning d'exécution"
        ordering = ["phase", "-created_at"]

    def __str__(self) -> str:
        return f"{self.get_phase_display()} — {self.planning.project.code}"


# model of an annexe dossier
class AnnexeDossier(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="annexe_dossier",
        verbose_name="Projet",
    )
    documents: models.QuerySet["AnnexeDocument"]

    class Meta:
        verbose_name = "Annexe"
        verbose_name_plural = "Annexes"

    def __str__(self) -> str:
        return f"Annexes ({self.project.code})"


# model of an annexe document
class AnnexeDocument(TimeStampedModel):
    Kind = AnnexeDocumentKind

    dossier = models.ForeignKey(
        AnnexeDossier,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Dossier annexes",
    )
    kind = models.CharField(
        max_length=32,
        choices=AnnexeDocumentKind.choices,
        verbose_name="Type de pièce",
    )
    fichier = models.FileField(
        upload_to="annexes/%Y/%m/",
        validators=file_validators(DOCUMENT_EXTENSIONS),
        verbose_name="Fichier",
        help_text="PDF, image (JPG, PNG), Word (DOC, DOCX) ou AutoCAD (DWG)",
    )

    class Meta:
        verbose_name = "Pièce jointe"
        verbose_name_plural = "Pièces jointes"
        ordering = ["kind", "-created_at"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} — {self.dossier.project.code}"


# model of a planning d'approvisionnement
class PlanningApprovisionnement(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="planning_approvisionnement",
        verbose_name="Projet",
    )
    documents: models.QuerySet["ApprovisionnementDocument"]

    class Meta:
        verbose_name = "Planning d'approvisionnement"
        verbose_name_plural = "Planning d'approvisionnement"

    def __str__(self) -> str:
        return f"Approvisionnement ({self.project.code})"


class ApprovisionnementDocument(TimeStampedModel):
    dossier = models.ForeignKey(
        PlanningApprovisionnement,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Approvisionnement",
    )
    fichier = models.FileField(
        upload_to="approvisionnement/%Y/%m/",
        validators=file_validators(DOSSIER_FILE_EXTENSIONS),
        verbose_name="Fichier",
        help_text="PDF, image, Word ou Excel",
    )

    class Meta:
        verbose_name = "Fichier approvisionnement"
        verbose_name_plural = "Fichiers approvisionnement"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Fichier approvisionnement ({self.dossier.project.code})"


# model of a planning matériel
class PlanningMateriel(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="planning_materiel",
        verbose_name="Projet",
    )
    documents: models.QuerySet["MaterielDocument"]

    class Meta:
        verbose_name = "Planning matériel"
        verbose_name_plural = "Planning matériel"

    def __str__(self) -> str:
        return f"Planning matériel ({self.project.code})"


class MaterielDocument(TimeStampedModel):
    dossier = models.ForeignKey(
        PlanningMateriel,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Planning matériel",
    )
    fichier = models.FileField(
        upload_to="planning_materiel/%Y/%m/",
        validators=file_validators(DOSSIER_FILE_EXTENSIONS),
        verbose_name="Fichier",
        help_text="PDF, image, Word ou Excel",
    )

    class Meta:
        verbose_name = "Fichier planning matériel"
        verbose_name_plural = "Fichiers planning matériel"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Fichier planning matériel ({self.dossier.project.code})"


# model of a dossier matériaux
class MateriauxDossier(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="materiaux_dossier",
        verbose_name="Projet",
    )
    documents: models.QuerySet["MateriauxDocument"]

    class Meta:
        verbose_name = "Matériaux"
        verbose_name_plural = "Matériaux"

    def __str__(self) -> str:
        return f"Matériaux ({self.project.code})"


class MateriauxDocument(TimeStampedModel):
    dossier = models.ForeignKey(
        MateriauxDossier,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Matériaux",
    )
    fichier = models.FileField(
        upload_to="materiaux/%Y/%m/",
        validators=file_validators(DOSSIER_FILE_EXTENSIONS),
        verbose_name="Fichier",
        help_text="PDF, image, Word ou Excel",
    )

    class Meta:
        verbose_name = "Fichier matériaux"
        verbose_name_plural = "Fichiers matériaux"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Fichier matériaux ({self.dossier.project.code})"


# model of an inventaire
class InventaireDossier(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="inventaire_dossier",
        verbose_name="Projet",
    )
    documents: models.QuerySet["InventaireDocument"]

    class Meta:
        verbose_name = "Inventaire"
        verbose_name_plural = "Inventaire"

    def __str__(self) -> str:
        return f"Inventaire ({self.project.code})"


class InventaireDocument(TimeStampedModel):
    dossier = models.ForeignKey(
        InventaireDossier,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Inventaire",
    )
    fichier = models.FileField(
        upload_to="inventaire/%Y/%m/",
        validators=file_validators(DOSSIER_FILE_EXTENSIONS),
        verbose_name="Fichier",
        help_text="PDF, image, Word ou Excel",
    )

    class Meta:
        verbose_name = "Fichier inventaire"
        verbose_name_plural = "Fichiers inventaire"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Fichier inventaire ({self.dossier.project.code})"


# Plans AutoCAD (.dwg) par projet
class PlanAutocadDossier(TimeStampedModel):
    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name="plan_autocad_dossier",
        verbose_name="Projet",
    )
    documents: models.QuerySet["PlanAutocadDocument"]

    class Meta:
        verbose_name = "Plan AutoCAD"
        verbose_name_plural = "Plans AutoCAD"

    def __str__(self) -> str:
        return f"Plans AutoCAD ({self.project.code})"


class PlanAutocadDocument(TimeStampedModel):
    dossier = models.ForeignKey(
        PlanAutocadDossier,
        on_delete=models.CASCADE,
        related_name="documents",
        verbose_name="Dossier plans AutoCAD",
    )
    fichier = models.FileField(
        upload_to="plans_autocad/%Y/%m/",
        validators=file_validators(DWG_EXTENSIONS),
        verbose_name="Fichier DWG",
        help_text="Fichier AutoCAD (.dwg) uniquement",
    )

    class Meta:
        verbose_name = "Plan AutoCAD"
        verbose_name_plural = "Plans AutoCAD"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        name = (getattr(self.fichier, "name", "") or "").rsplit("/", 1)[-1]
        return f"{name or 'Plan DWG'} — {self.dossier.project.code}"
