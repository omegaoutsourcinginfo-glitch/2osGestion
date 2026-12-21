"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path

from core.views import protected_media

urlpatterns = [
    path("", lambda request: redirect("admin:index"), name="root"),
    path(
        "admin/annexes/",
        lambda request: redirect("admin:projects_annexedossier_changelist"),
        name="admin_annexes",
    ),
    path(
        "admin/plans-autocad/",
        lambda request: redirect("admin:projects_planautocaddossier_changelist"),
        name="admin_plans_autocad",
    ),
    path("admin/", admin.site.urls),
    path("projets/", include("projects.urls")),
    # Staff-only media (never public static mount).
    path("media/<path:path>", protected_media, name="protected_media"),
]
