from django.db import models
from igrejas.models import Church
from django.conf import settings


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

class MinistryFunction(models.Model):

    class Category(models.TextChoices):
        INSTRUMENT = "INSTRUMENT", "Instrumento"
        VOCAL = "VOCAL", "Vocal"
        TECHNICAL = "TECHNICAL", "Técnica"
        MINISTRY = "MINISTRY", "Ministração e direção"
        OTHER = "OTHER", "Outros"

    name = models.CharField(
        "Nome", max_length=100, unique=True
    )

    category = models.CharField(
        "Categoria",
        max_length=20,
        choices=Category.choices
    )

    is_active = models.BooleanField(
        "Ativa", default=True
    )

    class Meta:
        verbose_name = "Função"
        verbose_name_plural = "Funções"
        ordering = ["name"]

    def __str__(self):
        return self.name

class TeamMember(models.Model):

    class AccessLevel(models.TextChoices):
        LEADER = "LEADER", "Líder"
        MEMBER = "MEMBER", "Integrante"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="team_memberships",
        verbose_name="Usuário"
    )

    team = models.ForeignKey(
        Team,
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name="Equipe"
    )

    functions = models.ManyToManyField(
        MinistryFunction,
        blank=True,
        related_name="memberships",
        verbose_name="Funções da equipe"
    )

    access_level = models.CharField(
        "Nível de acesso",
        max_length=20,
        choices=AccessLevel.choices,
        default=AccessLevel.MEMBER
    )

    is_active = models.BooleanField(
        "Ativo", default=True
    )

    removed_at = models.DateTimeField("Removido em", null=True, blank=True, editable=False)

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        verbose_name = "Integrante"
        verbose_name_plural = "Integrantes"

        constraints = [
            models.UniqueConstraint(
                fields=["user", "team"],
                name="unique_member_per_team"
            )
        ]

    def __str__(self):
        return f"{self.user.username} - {self.team.name}"    

class Unavailability(models.Model):
    class Shift(models.TextChoices):
        FULL = "FULL", "Dia inteiro"
        MORNING = "MORNING", "Manhã"
        NIGHT = "NIGHT", "Noite"

    shift = models.CharField("Turno", max_length=7, choices=Shift.choices,
                             default=Shift.FULL, db_default="FULL")
    team_only = models.BooleanField("Restringir sugestões apenas nesta equipe", default=False, db_default=False)

    member = models.ForeignKey(
        TeamMember,
        on_delete=models.PROTECT,
        related_name="unavailabilities",
        verbose_name="Integrante"
    )

    start_date = models.DateField("Data inicial")
    end_date = models.DateField("Data final")
    series_id = models.UUIDField("Série semanal", null=True, blank=True, editable=False, db_index=True)

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        verbose_name = "Indisponibilidade"
        verbose_name_plural = "Indisponibilidades"
        ordering = ["start_date"]

        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    end_date__gte=models.F("start_date")
                ),
                name="valid_unavailability_period",
                violation_error_message=(
                    "A data final não pode ser anterior "
                    "à data inicial."
                )
            )
        ]

    def __str__(self):
        return (
            f"{self.member} - "
            f"{self.start_date:%d/%m/%Y} até "
            f"{self.end_date:%d/%m/%Y} · {self.get_shift_display()}"
        )