from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"
    verbose_name = "Comptes & utilisateurs"

    def ready(self) -> None:
        # Register login signal handlers + project activity audit.
        from . import signals  # noqa: F401
        from .activity_signals import connect_activity_signals

        connect_activity_signals()
