from datetime import timedelta

from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from equipe.models import Team, TeamMember, MinistryFunction

class Event(models.Model):

    is_published = models.BooleanField(
        "Publicado",
        default=False
    )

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

    additional_teams = models.ManyToManyField(
        Team,
        blank=True,
        related_name="additional_events",
        verbose_name="Equipes adicionais",
    )

    @property
    def participating_teams(self):
        # Historical teams are retained, even if they are now inactive.
        return [self.team] + [
            team for team in self.additional_teams.all()
            if team.pk != self.team_id and team.church_id == self.team.church_id
        ]

    @property
    def team_names(self):
        return " / ".join(team.name for team in self.participating_teams)

    def includes_team(self, team_id):
        return team_id == self.team_id or (
            self.pk is not None and self.additional_teams.filter(
                pk=team_id, church_id=self.team.church_id
            ).exists()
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

class EventAssignment(models.Model):

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pendente"
        CONFIRMED = "CONFIRMED", "Confirmado"
        DECLINED = "DECLINED", "Recusado"

    event = models.ForeignKey(
        Event,
        on_delete=models.PROTECT,
        related_name="assignments",
        verbose_name="Evento"
    )

    member = models.ForeignKey(
        TeamMember,
        on_delete=models.PROTECT,
        related_name="event_assignments",
        verbose_name="Integrante"
    )

    function = models.ForeignKey(
        MinistryFunction,
        on_delete=models.PROTECT,
        verbose_name="Função"
    )

    status = models.CharField(
        "Confirmação",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )

    notes = models.TextField(
        "Observações",
        blank=True
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        verbose_name = "Escalação"
        verbose_name_plural = "Escalações"

        constraints = [
            models.UniqueConstraint(
                fields=["event", "member", "function"],
                name="unique_event_member_function"
            )
        ]

    def __str__(self):
        return (
            f"{self.event} - "
            f"{self.member.user.username} - "
            f"{self.function}"
        )

    @staticmethod
    def exclusive_function_group(category):
        """One instrument and one vocal/ministry role per person and event."""
        if category == MinistryFunction.Category.INSTRUMENT:
            return (MinistryFunction.Category.INSTRUMENT,)
        if category in (MinistryFunction.Category.VOCAL, MinistryFunction.Category.MINISTRY):
            return (MinistryFunction.Category.VOCAL, MinistryFunction.Category.MINISTRY)
        return ()

    @classmethod
    def active_exclusive_assignments(cls, event_id):
        return cls.objects.filter(
            event_id=event_id,
            function__category__in=(MinistryFunction.Category.INSTRUMENT,
                                   MinistryFunction.Category.VOCAL,
                                   MinistryFunction.Category.MINISTRY),
        ).exclude(status=cls.Status.DECLINED)

    @classmethod
    def active_instrument_assignments(cls, event_id):
        return cls.active_exclusive_assignments(event_id).filter(
            function__category=MinistryFunction.Category.INSTRUMENT,
        )

    def clean(self):
        super().clean()

        if not all([
            self.event_id,
            self.member_id,
            self.function_id
        ]):
            return

        event = self.event
        member = self.member

        if not event.includes_team(member.team_id):
            raise ValidationError({
                "member": "O integrante não pertence às equipes deste evento."
            })

        if event.status == Event.Status.CANCELLED:
            if self._state.adding:
                raise ValidationError(
                    "Não é possível escalar um evento cancelado."
                )
            return

        if self.status == self.Status.DECLINED:
            return

        if (not member.is_active or not member.user.is_active
                or not member.team.is_active or not member.team.church.is_active):
            raise ValidationError({
                "member": "Este integrante está inativo."
            })

        if not self.function.is_active:
            raise ValidationError({
                "function": "Esta função está inativa."
            })

        if not member.functions.filter(
            pk=self.function_id
        ).exists():
            raise ValidationError({
                "function": (
                    "O integrante não está habilitado "
                    "para esta função."
                )
            })

        # Roles are exclusive by group, across all memberships of the user.
        group = self.exclusive_function_group(self.function.category)
        if group and self.active_exclusive_assignments(event.pk).filter(
            member__user_id=member.user_id,
            function__category__in=group,
        ).exclude(pk=self.pk).exists():
            if self.function.category == MinistryFunction.Category.INSTRUMENT:
                message = (
                    "Este integrante já está escalado em um instrumento neste evento. "
                    "Remova a escalação anterior para trocar de instrumento."
                )
            else:
                message = (
                    "Este integrante já está escalado em uma função vocal ou de ministração neste evento. "
                    "Remova a escalação anterior para trocar de função."
                )
            raise ValidationError({"function": message})

        if not event.start_at or not event.end_at:
            return

        start_date = timezone.localtime(
            event.start_at
        ).date()

        end_date = timezone.localtime(
            event.end_at - timedelta(microseconds=1)
        ).date()

        unavailable = member.unavailabilities.filter(
            start_date__lte=end_date,
            end_date__gte=start_date
        ).exists()

        if unavailable:
            raise ValidationError({
                "member": (
                    "O integrante está indisponível "
                    "neste período."
                )
            })

        conflict = EventAssignment.objects.filter(
            member__user_id=member.user_id,
            event__status=Event.Status.SCHEDULED,
            event__start_at__lt=event.end_at,
            event__end_at__gt=event.start_at
        ).exclude(
            event_id=event.pk
        ).exclude(
            status=self.Status.DECLINED
        ).exists()

        if conflict:
            raise ValidationError({
                "member": (
                    "O integrante já está escalado "
                    "em outro evento neste horário."
                )
            })


class SubstitutionRequest(models.Model):
    """A private request to release a confirmed assignment after approval."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Aguardando análise"
        APPROVED = "APPROVED", "Aprovada"
        REJECTED = "REJECTED", "Recusada"
        CANCELLED = "CANCELLED", "Cancelada"

    assignment = models.ForeignKey(
        EventAssignment, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="substitution_requests",
    )
    # Snapshot of the authorized slot; approval deletes only the old assignment.
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="substitution_requests")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="substitution_requests")
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="requested_substitutions",
    )
    function = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT)
    reason = models.CharField("Observação (opcional)", max_length=300, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    replacement = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="received_substitutions",
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="reviewed_substitutions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Solicitação de substituição"
        verbose_name_plural = "Solicitações de substituição"
        constraints = [models.UniqueConstraint(
            fields=["assignment"], condition=models.Q(status="PENDING"),
            name="unique_pending_substitution",
        )]
