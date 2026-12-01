from django.contrib import admin
from unfold.admin import ModelAdmin

from accounts.models import ActivityLog


@admin.register(ActivityLog)
class ActivityLogAdmin(ModelAdmin):
    list_display = (
        "created_at",
        "actor",
        "action",
        "project_code",
        "summary",
        "details_short",
    )
    list_filter = ("action", "model_name", "created_at")
    search_fields = (
        "summary",
        "details",
        "object_repr",
        "project_code",
        "actor__email",
        "actor__first_name",
        "actor__last_name",
    )
    readonly_fields = (
        "actor",
        "action",
        "app_label",
        "model_name",
        "object_id",
        "object_repr",
        "project_code",
        "summary",
        "details",
        "created_at",
    )
    ordering = ("-created_at",)
    list_select_related = ("actor",)
    list_per_page = 40
    actions = None
    date_hierarchy = "created_at"

    @admin.display(description="Détails")
    def details_short(self, obj):
        text = (obj.details or "").strip()
        if len(text) > 80:
            return text[:77] + "…"
        return text or "—"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return bool(getattr(request.user, "is_superuser", False))

    def has_module_permission(self, request):
        return bool(getattr(request.user, "is_superuser", False))

    def has_view_permission(self, request, obj=None):
        return bool(getattr(request.user, "is_superuser", False))
