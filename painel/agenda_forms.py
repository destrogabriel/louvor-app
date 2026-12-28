from copy import copy

from django import forms
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.utils import timezone

from equipe.availability import unavailable_for
from equipe.models import (
    Team,
    TeamMember,
    MinistryFunction,
)

from escalas.models import Event, EventAssignment
from escalas.team_roles import team_categories
from escalas.regular_program import EBD_TITLE, YOUTH_TITLE, skips_rehearsal


class EventForm(forms.ModelForm):

    class Meta:
        model = Event

        fields = [
            "team",
            "additional_teams",
            "title",
            "event_type",
            "start_at",
            "end_at",
            "rehearsal_start_at",
            "is_communion",
            "location",
            "notes",
        ]

        widgets = {
            "additional_teams": forms.CheckboxSelectMultiple,
            "start_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"}
            ),
            "end_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"}
            ),
            "rehearsal_start_at": forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, teams, shared_edit=False, **kwargs):
        super().__init__(*args, **kwargs)

        rehearsal = self.fields["rehearsal_start_at"]
        rehearsal.help_text = "Informe o início apenas se houver ensaio."
        rehearsal.widget.attrs.update({
            "data-slot": self.instance.regular_key.rsplit(":", 1)[-1],
            "data-ebd": EBD_TITLE, "data-youth": YOUTH_TITLE,
        })
        self.fields["team"].queryset = teams.select_related("church")
        self.fields["team"].label = "Equipe principal (coordenação)"
        self.fields["additional_teams"].help_text = (
            "Marque outras equipes da mesma igreja. Não marque a equipe principal novamente. "
            "Cada líder gerencia apenas os integrantes de suas equipes."
        )
        choices = Team.objects.filter(
            church_id__in=teams.values("church_id"), is_active=True, church__is_active=True
        )
        if self.instance.pk:
            self.fields["team"].disabled = True
            # A participating leader may edit shared programming, never the
            # coordinator or participating teams unless they manage the primary.
            if shared_edit:
                self.fields["team"].queryset = Team.objects.filter(pk=self.instance.team_id)
                self.fields["additional_teams"].disabled = True
                self.fields["event_type"].disabled = True
            choices = Team.objects.filter(church_id=self.instance.team.church_id).filter(
                Q(is_active=True) | Q(additional_events=self.instance)
            ).exclude(pk=self.instance.team_id)
            # Regular services allow rescheduling within the same day, with
            # conflict revalidation and change notices. Preserve old locking
            # for other types and for events already started.
            self.edit_regular_times = bool(self.instance.regular_key and self.instance.arrival_at and self.instance.arrival_at > timezone.now())
            if (self.instance.assignments.exists() or self.instance.is_published) and not self.edit_regular_times:
                self.fields["start_at"].disabled = True
                self.fields["end_at"].disabled = True
                self.fields["rehearsal_start_at"].disabled = True
            fixed_slot = self.instance.regular_key.endswith((":ebd", ":friday"))
            if (fixed_slot or rehearsal.disabled) and skips_rehearsal(
                self.instance.event_type, timezone.localtime(self.instance.start_at), self.instance.regular_key,
                self.instance.title, self.instance.is_communion
            ):
                self.fields.pop("rehearsal_start_at")
        self.fields["additional_teams"].queryset = choices.select_related("church").distinct()

    def clean(self):
        data = super().clean()
        team = data.get("team")
        additional = data.get("additional_teams")
        start = data.get("start_at")
        skip = start and skips_rehearsal(
            data.get("event_type"), timezone.localtime(start), self.instance.regular_key,
            data.get("title", ""), data.get("is_communion", False)
        )
        if "rehearsal_start_at" not in self.fields:
            # Changing the event type must not reactivate a hidden legacy time.
            if not skip:
                data["rehearsal_start_at"] = None
        elif skip:
            # A previously open form may still submit its old suggestion.
            data["rehearsal_start_at"] = None
            self.errors.pop("rehearsal_start_at", None)
        if team is None or additional is None:
            return data
        if additional.filter(pk=team.pk).exists():
            self.add_error("additional_teams", "A equipe principal já participa do evento.")
        elif additional.exclude(church_id=team.church_id).exists():
            self.add_error("additional_teams", "Selecione apenas equipes da mesma igreja.")
        elif self.instance.pk:
            removed = self.instance.additional_teams.exclude(pk__in=additional)
            if removed.exists() and (
                self.instance.is_published
                or self.instance.assignments.filter(member__team__in=removed).exists()
            ):
                self.add_error("additional_teams", "Não é possível retirar equipes com escalações ou de eventos publicados.")
        if self.instance.pk and getattr(self, "edit_regular_times", False):
            start, end = data.get("start_at"), data.get("end_at")
            if start and end:
                if timezone.localtime(start).date() != timezone.localtime(self.instance.start_at).date():
                    self.add_error("start_at", "Para trocar a data de um culto regular, revise a programação com o administrador.")
                elif start <= timezone.now():
                    self.add_error("start_at", "Informe um horário futuro.")
                else:
                    proposed = copy(self.instance)
                    proposed.start_at, proposed.end_at = start, end
                    proposed.title = data.get("title", self.instance.title)
                    proposed.event_type = data.get("event_type", self.instance.event_type)
                    proposed.is_communion = data.get("is_communion", self.instance.is_communion)
                    proposed.rehearsal_start_at = data.get("rehearsal_start_at")
                    if proposed.arrival_at <= timezone.now():
                        self.add_error("rehearsal_start_at", "O início da programação precisa ser futuro.")
                    users = self.instance.assignments.exclude(status=EventAssignment.Status.DECLINED).values("member__user_id")
                    if EventAssignment.overlapping(proposed).filter(member__user_id__in=users).exists():
                        self.add_error("start_at", "O novo horário coincide com outra escala de um integrante.")
                    current = self.instance.assignments.exclude(status=EventAssignment.Status.DECLINED)
                    if (proposed.arrival_at, end) != (self.instance.arrival_at, self.instance.end_at) and unavailable_for(
                        proposed
                    ).filter(member_id__in=current.values("member_id")).exists():
                        self.add_error("start_at", "O novo horário coincide com uma indisponibilidade da escala.")
        return data


class AssignmentForm(forms.ModelForm):

    class Meta:
        model = EventAssignment

        fields = ["member", "function", "notes"]

        widgets = {
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, event, teams, **kwargs):
        super().__init__(*args, **kwargs)

        self.instance.event = event

        unavailable = unavailable_for(event).filter(member_id=OuterRef("pk"))

        members = TeamMember.objects.filter(
            team__in=teams,
            is_active=True,
            user__is_active=True
        ).select_related(
            "user", "team"
        ).annotate(
            is_unavailable=Exists(unavailable)
        ).order_by(
            "is_unavailable",
            "team__name",
            "user__first_name",
            "user__username"
        )

        active_functions = MinistryFunction.objects.filter(is_active=True).order_by("name", "pk")
        members = members.prefetch_related(Prefetch(
            "functions", queryset=active_functions, to_attr="assignment_functions",
        ))
        self.fields["member"].queryset = members

        self.fields["member"].label_from_instance = (
            self.member_label
        )

        # Materialize once for the visible options, availability warnings and
        # client-side function map. ModelChoiceField still validates POSTs
        # against its original authorized queryset.
        members = list(members)
        church = event.team.church
        for member in members:
            categories = team_categories(member.team_id, church)
            if categories:
                member.assignment_functions = [fn for fn in member.assignment_functions if fn.category in categories]
        member_field = self.fields["member"]
        self.unavailable_members = [member for member in members if member.is_unavailable]

        # Use user IDs rather than membership IDs: the same musician can
        # participate in multiple teams. One query for the entire event.
        occupied_groups = {
            (user_id, EventAssignment.exclusive_function_group(category))
            for user_id, category in EventAssignment.active_exclusive_assignments(event.pk)
            .values_list("member__user_id", "function__category")
        }
        # The unique event/member/function constraint applies even to a
        # declined assignment and to nonexclusive technical/other functions.
        existing_pairs = set(EventAssignment.objects.filter(event=event)
                             .values_list("member_id", "function_id"))
        self.member_functions = {
            str(member.pk): [
                [str(function.pk), function.name]
                for function in member.assignment_functions
                if (member.user_id, EventAssignment.exclusive_function_group(function.category))
                not in occupied_groups and (member.pk, function.pk) not in existing_pairs
            ]
            for member in members
        }
        # Hide members with no remaining roles, rather than offering a name
        # whose function selector would be empty. Keep the full queryset and
        # map for POST validation and precise errors on stale submissions.
        selectable_members = [member for member in members if self.member_functions[str(member.pk)]]
        member_field.empty_label = (
            "Selecione um integrante" if selectable_members else
            "Nenhum integrante com função disponível"
        )
        member_field.choices = [("", member_field.empty_label)] + [
            (member.pk, self.member_label(member)) for member in selectable_members
        ]
        member_field.help_text = (
            "Integrantes sem funções restantes neste evento não aparecem na lista."
        )
        selected = self.data.get(self.add_prefix("member")) if self.is_bound else self.initial.get("member")
        try:
            selected_key = str(int(selected))
        except (ValueError, TypeError, OverflowError):
            selected_key = ""
        selected_member = next((member for member in members if str(member.pk) == selected_key), None)
        choices = self.member_functions.get(selected_key, [])
        # Restrict POST to authorized functions. Model.clean supplies the
        # specific conflict error even for a stale or forged submission.
        allowed_ids = [fn.pk for fn in selected_member.assignment_functions] if selected_member else []
        self.fields["function"].queryset = active_functions.filter(pk__in=allowed_ids)
        self.fields["function"].empty_label = (
            "Selecione a função" if choices else
            "Nenhuma função disponível" if selected_member else
            "Selecione um integrante primeiro"
        )
        self.fields["function"].help_text = (
            "São exibidas apenas as funções habilitadas e disponíveis. "
            "É permitido um instrumento e uma função vocal ou de ministração por evento."
        )

    @staticmethod
    def member_label(member):

        name = (
            member.user.get_full_name()
            or member.user.username
        )

        label = f"{member.team.name} — {name}"
        if member.is_unavailable:
            return f"{label} - INDISPONÍVEL"

        return label

    def clean_member(self):

        member = self.cleaned_data["member"]

        if member.is_unavailable:
            raise forms.ValidationError(
                "Este integrante está indisponível "
                "na data do evento."
            )

        return member

    def clean(self):

        data = super().clean()

        member = data.get("member")
        function = data.get("function")

        if member and function:

            exists = EventAssignment.objects.filter(
                event=self.instance.event,
                member=member,
                function=function
            ).exists()

            if exists:
                raise forms.ValidationError(
                    "Este integrante já está escalado "
                    "nesta função."
                )

        return data
