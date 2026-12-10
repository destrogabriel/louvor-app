from django.apps import AppConfig


class NotificacoesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "notificacoes"
    verbose_name = "Notificações"

    def ready(self):
        from . import push_signals  # noqa: F401
