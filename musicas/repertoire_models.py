from django.core.exceptions import ValidationError
from django.db import models

from escalas.models import Event


class EventSong(models.Model):
    event = models.ForeignKey(
        "escalas.Event",
        on_delete=models.PROTECT,
        related_name="repertoire_items",
        verbose_name="Evento",
    )
    song = models.ForeignKey(
        "musicas.Song",
        on_delete=models.PROTECT,
        related_name="repertoire_items",
        verbose_name="Música",
    )
    position = models.PositiveIntegerField("Posição")
    execution_key = models.CharField(
        "Tom de execução", max_length=12, blank=True
    )
    notes = models.TextField("Observações", blank=True)

    class Meta:
        verbose_name = "Música do repertório"
        verbose_name_plural = "Músicas do repertório"
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "song"],
                name="unique_song_per_event",
            ),
            models.UniqueConstraint(
                fields=["event", "position"],
                name="unique_repertoire_position",
            ),
            models.CheckConstraint(
                condition=models.Q(position__gte=1),
                name="repertoire_position_positive",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.event_id or not self.song_id:
            return
        if self.event.team.church_id != self.song.team.church_id:
            raise ValidationError({
                "song": "Selecione uma música da mesma igreja do evento."
            })
        if self.event.status != Event.Status.SCHEDULED:
            raise ValidationError("Este evento não pode ser alterado.")
        if self._state.adding and not self.song.is_active:
            raise ValidationError({
                "song": "Esta música está arquivada."
            })

    def __str__(self):
        return f"{self.event} - {self.song}"
