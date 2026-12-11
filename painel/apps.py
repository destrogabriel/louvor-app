from django.apps import AppConfig


class PainelConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'painel'

    def ready(self):
        from .audit import connect_audit_signals
        connect_audit_signals()
