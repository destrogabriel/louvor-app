from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from equipe.availability import unavailable_for
from equipe.models import Team, TeamMember, MinistryFunction
from .regular_program import EBD_TITLE, skips_rehearsal


class EventQuerySet(models.QuerySet):
    def with_team_labels(self):
        """Load the role of each guest without querying the rotation per event."""
        return self.select_related("team__church__weekly_rotation").defer(
            "team__church__weekly_rotation__program_settings",
        ).prefetch_related("additional_teams", "guest_teams")


class Event(models.Model):
    objects = EventQuerySet.as_manager()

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

    # An invitation replaces the automatic roster only for this service.
    # Keep the participating teams intact for permissions, history and manual edits.
    guest_teams = models.ManyToManyField(
        Team, blank=True, editable=False, related_name="guest_events",
        verbose_name="Equipes convidadas",
    )

    @property
    def guest_team_ids(self):
        return {team.pk for team in self.guest_teams.all()} if self.pk else set()

    @property
    def participating_teams(self):
        # Historical teams are retained, even if they are now inactive.
        return [self.team] + [
            team for team in self.additional_teams.all()
            if team.pk != self.team_id and team.church_id == self.team.church_id
        ]

    def roster_teams(self, *, keep=()):
        """Display the base saved for the first EBD without changing ownership.

        Older services have both teams linked. Use the actual linked base even
        if the rotation anchor has since changed. Keep custom formations and
        expose any historical slots when rendering the detailed roster.
        """
        teams = self.participating_teams
        if len(teams) != 2 or not self.is_first_sunday_ebd:
            return teams
        rotation = getattr(self.team.church, "weekly_rotation", None)
        if rotation is None:
            return teams
        ids = {team.pk for team in teams}
        if rotation.worship_team_id in ids and ids.intersection((rotation.first_base_id, rotation.second_base_id)):
            return [team for team in teams if team.pk != rotation.worship_team_id or team.pk in keep]
        return teams

    def guest_team_label(self, team):
        """Identify the invited formation, not the local team it replaces."""
        rotation = getattr(self.team.church, "weekly_rotation", None)
        if rotation:
            worship = team.pk == rotation.worship_team_id
            base = team.pk in (rotation.first_base_id, rotation.second_base_id)
        else:
            # Conventional names in churches without a configured rotation.
            name = " ".join(team.name.casefold().split())
            worship = name in ("louvor", "grupo de louvor", "equipe de louvor")
            base = name in ("base", "base x", "base y")
        if worship:
            return "Equipe de louvor convidada"
        if base:
            return "Base convidada"
        return f"{team.name} (convidada)"

    @property
    def team_names(self):
        guests = self.guest_team_ids
        return " / ".join(self.guest_team_label(t) if t.pk in guests else t.name
                          for t in self.roster_teams())

    @property
    def primary_team_label(self):
        team = self.roster_teams()[0] if self.is_first_sunday_ebd else self.team
        return self.guest_team_label(team) if team.pk in self.guest_team_ids else team.name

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

    regular_key = models.CharField("Identificador da programação regular", max_length=32, blank=True, default="", editable=False)
    is_communion = models.BooleanField("Santa Ceia do Senhor", default=False)
    rehearsal_start_at = models.DateTimeField("Horário do ensaio (opcional)", null=True, blank=True)

    @property
    def is_first_sunday_ebd(self):
        if self.event_type != self.EventType.SERVICE or not self.start_at:
            return False
        start = timezone.localtime(self.start_at)
        day = start.date()
        # The stable key survives changes to the title and service time.
        return day.weekday() == 6 and day.day <= 7 and (
            self.regular_key == f"{day}:ebd" or
            (not self.regular_key and self.is_communion and start.hour < 12)
        )

    @property
    def effective_rehearsal(self):
        # Ignore old automatic times without rewriting stored events.
        if self.rehearsal_start_at and self.start_at and skips_rehearsal(
            self.event_type, timezone.localtime(self.start_at), self.regular_key, self.title, self.is_communion
        ):
            return None
        return self.rehearsal_start_at

    @property
    def arrival_at(self):
        return self.effective_rehearsal or self.start_at

    @staticmethod
    def arrives_before(end, prefix=""):
        """Query equivalent of arrival_at < end, also for old EBD/Friday records."""
        def match(**lookups):
            return models.Q(**{prefix + key: value for key, value in lookups.items()})

        no_rehearsal = match(event_type="SERVICE") & (
            match(start_at__iso_week_day=5) | match(regular_key__endswith=":friday")
            | match(regular_key__endswith=":ebd")
            | (match(regular_key="") & (
                match(title__iregex=EBD_TITLE)
                | match(is_communion=True, start_at__iso_week_day=7, start_at__day__lte=7, start_at__hour__lt=12)
            ))
        )
        return match(start_at__lt=end) | (match(rehearsal_start_at__lt=end) & ~no_rehearsal)

    def clean(self):
        super().clean()
        if self.effective_rehearsal and self.start_at:
            if (self.rehearsal_start_at >= self.start_at or
                    timezone.localtime(self.rehearsal_start_at).date() != timezone.localtime(self.start_at).date()):
                raise ValidationError({"rehearsal_start_at": "O ensaio deve começar antes do culto, no mesmo dia."})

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

    # Keep refusals in history. If a replacement is removed, the place opens again.
    replaced_by = models.OneToOneField(
        "self", null=True, blank=True, editable=False, on_delete=models.SET_NULL,
        related_name="replaces", verbose_name="Escalação substituta",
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

    @classmethod
    def overlapping(cls, event):
        return cls.objects.filter(
            event__status=Event.Status.SCHEDULED, event__end_at__gt=event.arrival_at,
        ).filter(Event.arrives_before(event.end_at, "event__")).exclude(
            event_id=event.pk
        ).exclude(status=cls.Status.DECLINED)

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

        if unavailable_for(event).filter(member=member).exists():
            raise ValidationError({
                "member": (
                    "O integrante está indisponível "
                    "neste período."
                )
            })

        conflict = EventAssignment.overlapping(event).filter(member__user_id=member.user_id).exists()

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


class WeeklyRotation(models.Model):
    """One explicitly configured weekly rotation per church."""
    church = models.OneToOneField("igrejas.Church", on_delete=models.PROTECT,
                                 related_name="weekly_rotation", verbose_name="Igreja")
    worship_team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+", verbose_name="Equipe de louvor")
    first_base = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+", verbose_name="Base da semana inicial")
    second_base = models.ForeignKey(Team, on_delete=models.PROTECT, related_name="+", verbose_name="Outra base")
    anchor_monday = models.DateField("Segunda-feira inicial do rodízio")
    program_settings = models.JSONField("Programação recorrente", default=dict, blank=True)
    soprano = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Soprano')
    contralto = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Contralto')
    tenor = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Tenor')
    minister = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Ministro de louvor')
    guitar = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Guitarra')
    drums = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Bateria')
    keys = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Teclado')
    bass = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Contrabaixo')
    acoustic = models.ForeignKey(MinistryFunction, on_delete=models.PROTECT, related_name="+", verbose_name='Violão (opcional)', blank=True, null=True)

    ROLE_SPECS = (
        ('soprano', 'Soprano', MinistryFunction.Category.VOCAL, ('soprano',)),
        ('contralto', 'Contralto', MinistryFunction.Category.VOCAL, ('contralto',)),
        ('tenor', 'Tenor', MinistryFunction.Category.VOCAL, ('tenor',)),
        ('minister', 'Ministro de louvor', MinistryFunction.Category.MINISTRY, ('ministro de louvor', 'ministro')),
        ('guitar', 'Guitarra', MinistryFunction.Category.INSTRUMENT, ('guitarra',)),
        ('drums', 'Bateria', MinistryFunction.Category.INSTRUMENT, ('bateria',)),
        ('keys', 'Teclado', MinistryFunction.Category.INSTRUMENT, ('teclado',)),
        ('bass', 'Contrabaixo', MinistryFunction.Category.INSTRUMENT, ('contrabaixo', 'contra baixo', 'baixo')),
        ('acoustic', 'Violão (opcional)', MinistryFunction.Category.INSTRUMENT, ('violão', 'violao')),
    )

    class Meta:
        verbose_name = "Rodízio semanal"
        verbose_name_plural = "Rodízios semanais"

    def __str__(self):
        return f"Rodízio semanal — {self.church}"

    @property
    def team_ids(self):
        return (self.worship_team_id, self.first_base_id, self.second_base_id)

    def clean(self):
        super().clean()
        errors = {}
        if self.anchor_monday and self.anchor_monday.weekday() != 0:
            errors["anchor_monday"] = "Informe uma segunda-feira."
        fields = ("worship_team", "first_base", "second_base")
        ids = [getattr(self, field + "_id") for field in fields]
        if all(ids) and len(set(ids)) != 3:
            errors["second_base"] = "Selecione três equipes distintas."
        teams = Team.objects.in_bulk([pk for pk in ids if pk is not None])
        for field, pk in zip(fields, ids):
            if pk is not None and (pk not in teams or not teams[pk].is_active
                    or teams[pk].church_id != self.church_id):
                errors[field] = "Selecione uma equipe ativa da mesma igreja."
        seen = set()
        for field, _, category, _ in self.ROLE_SPECS:
            pk = getattr(self, field + "_id")
            if pk is None:
                continue
            if pk in seen:
                errors[field] = "Cada vaga deve utilizar uma função distinta."
            elif not MinistryFunction.objects.filter(pk=pk, is_active=True, category=category).exists():
                errors[field] = "Selecione uma função ativa da categoria correta."
            seen.add(pk)
        if errors:
            raise ValidationError(errors)


class LeaderBasePreference(models.Model):
    """An administrator's override of the oldest leadership link, per rotation."""
    rotation = models.ForeignKey(WeeklyRotation, on_delete=models.CASCADE, verbose_name="Rodízio")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name="Líder")
    team = models.ForeignKey(Team, on_delete=models.CASCADE, verbose_name="Base do rodízio")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["rotation", "user"], name="one_base_per_leader_rotation")
        ]
        verbose_name = "Base do líder"
        verbose_name_plural = "Bases dos líderes"
