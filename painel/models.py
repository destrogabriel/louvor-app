from django.db import models


class AuditEntry(models.Model):
    """A historical record, deliberately independent of deleted users and objects."""

    class Action(models.TextChoices):
        CREATE = "create", "Criação"
        UPDATE = "update", "Alteração"
        DELETE = "delete", "Exclusão"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor_id = models.PositiveBigIntegerField(db_index=True)
    actor_name = models.CharField(max_length=150)
    action = models.CharField(max_length=8, choices=Action.choices)
    target_type = models.CharField(max_length=80, db_index=True)
    target_id = models.PositiveBigIntegerField()
    references = models.JSONField(default=dict)
    changes = models.JSONField(default=list)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Registro de auditoria"
        verbose_name_plural = "Registros de auditoria"
