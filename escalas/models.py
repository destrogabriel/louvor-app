from django.db import models
from equipe.models import Team


class Event(models.Model):

    class EventType(models.TextChoices):
        SERVICE = "SERVICE", "Culto"
        REHEARSAL = "REHEARSAL", "Ensaio"
        SPECIAL = "SPECIAL", "Evento especial"
        OTHER = "OTHER", "Outros"

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Programado"
        CANCELLED = "CANCELLED", "Cancelado"

    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="events",
        verbose_name="Equipe"
    )

    title = models.CharField(
        "Título", max_length=150
    )

    event_type = models.CharField(
        "Tipo de evento",
        max_length=20,
        choices=EventType.choices
    )

    start_at = models.DateTimeField(
        "Início"
    )

    end_at = models.DateTimeField(
        "Término"
    )

    location = models.CharField(
        "Local",
        max_length=150,
        blank=True
    )

    notes = models.TextField(
        "Observações", blank=True
    )

    status = models.CharField(
        "Status",
        max_length=20,
        choices=Status.choices,
        default=Status.SCHEDULED
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        verbose_name = "Evento"
        verbose_name_plural = "Eventos"
        ordering = ["start_at"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    end_at__gt=models.F("start_at")
                ),
                name="event_end_after_start",
                violation_error_message=(
                    "O término deve ser posterior ao início."
                )
            )
        ]

    def __str__(self):
        return self.title