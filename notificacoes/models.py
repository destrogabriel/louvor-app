from django.conf import settings
from django.db import models


class AssignmentNoticeRead(models.Model):
    """Read receipt for an upcoming assignment. Its owner is the assignee."""

    assignment = models.OneToOneField(
        "escalas.EventAssignment",
        on_delete=models.CASCADE,
        related_name="notice_read",
        verbose_name="Escalação",
    )
    read_at = models.DateTimeField("Lida em", auto_now_add=True)

    class Meta:
        verbose_name = "Leitura de aviso de escala"
        verbose_name_plural = "Leituras de avisos de escala"

    def __str__(self):
        return f"Escalação {self.assignment_id} - lida"


class EventUpdateNotice(models.Model):
    class Kind(models.TextChoices):
        EVENT = "EVENT", "Programação alterada"
        REPERTOIRE = "REPERTOIRE", "Repertório atualizado"
        REMOVED = "REMOVED", "Escala alterada"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="event_update_notices",
    )
    event = models.ForeignKey(
        "escalas.Event", on_delete=models.CASCADE,
        related_name="update_notices",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    message = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["recipient", "read_at", "-created_at"], name="notice_recipient_read_idx")]
        verbose_name = "Aviso de atualização"
        verbose_name_plural = "Avisos de atualização"
