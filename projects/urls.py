from django.urls import path

from . import views

app_name = "projects"

urlpatterns = [
    path(
        "autocomplete/",
        views.project_search_autocomplete,
        name="search_autocomplete",
    ),
    # Autofill FP/CMT/Total when a Projet is chosen on Planning financier.
    path(
        "financement/by-project/",
        views.financement_by_project,
        name="financement_by_project",
    ),
    # Live CPC IV preview used by financement_total.js (before save).
    path(
        "cpc/preview-total/",
        views.cpc_preview_total,
        name="cpc_preview_total",
    ),
    path(
        "dashboard/",
        views.dashboard_home,
        name="dashboard_home",
    ),
    path(
        "dashboard/recent/",
        views.dashboard_recent,
        name="dashboard_recent",
    ),
    path(
        "<str:code>/fiche/",
        views.project_fiche,
        name="project_fiche",
    ),
    path(
        "<str:code>/onglet/<str:tab>/",
        views.project_tab,
        name="project_tab",
    ),
    path(
        "<str:code>/autocad/<int:pk>/delete/",
        views.autocad_document_delete,
        name="autocad_document_delete",
    ),
    path("<str:code>/", views.project_detail, name="project_detail"),
]
