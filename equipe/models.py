from django.db import models
from igrejas.models import Church


class Team(models.Model):
    church = models.ForeignKey(
        Church,
        on_delete=models.PROTECT,
        related_name="teams",
        verbose_name="Igreja"
    )

    name = models.CharField("Nome", max_length=100)
    description = models.TextField("Descrição", blank=True)
    is_active = models.BooleanField("Ativa", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Equipe"
        verbose_name_plural = "Equipes"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["church", "name"],
                name="unique_team_per_church"
            )
        ]

    def __str__(self):
        return f"{self.name} - {self.church.name}"