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
