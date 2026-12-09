from datetime import timedelta

from django import forms
from django.db.models import Exists, OuterRef
from django.utils import timezone

from equipe.models import (
    TeamMember,
    MinistryFunction,
    Unavailability,
)

from escalas.models import Event, EventAssignment


class EventForm(forms.ModelForm):

    class Meta:
        model = Event

        fields = [
            "team",
            "title",
            "event_type",
            "start_at",
            "end_at",
            "location",
            "notes",
        ]

        widgets = {
            "start_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"}
            ),
            "end_at": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"}
            ),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, teams, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["team"].queryset = teams

        if self.instance.pk:
            self.fields["team"].disabled = True

            if self.instance.assignments.exists():
                self.fields["start_at"].disabled = True
                self.fields["end_at"].disabled = True
        if (
            self.instance.pk
            and self.instance.repertoire_items.exists()
        ):
            self.fields["team"].disabled = True


class AssignmentForm(forms.ModelForm):

    class Meta:
        model = EventAssignment

        fields = ["member", "function", "notes"]

        widgets = {
            "notes": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)

        self.instance.event = event

        start_date = timezone.localtime(
            event.start_at
        ).date()

        end_date = timezone.localtime(
            event.end_at - timedelta(microseconds=1)
        ).date()

        unavailable = Unavailability.objects.filter(
            member_id=OuterRef("pk"),
            start_date__lte=end_date,
            end_date__gte=start_date
        )

        members = TeamMember.objects.filter(
            team=event.team,
            is_active=True,
            user__is_active=True
        ).select_related(
            "user"
        ).annotate(
            is_unavailable=Exists(unavailable)
        ).order_by(
            "is_unavailable",
            "user__first_name",
            "user__username"
        )

        self.fields["member"].queryset = members

        self.fields["member"].label_from_instance = (
            self.member_label
        )

        self.unavailable_members = members.filter(
            is_unavailable=True
        )

        self.fields["function"].queryset = (
            MinistryFunction.objects.filter(
                is_active=True
            )
        )

    @staticmethod
    def member_label(member):

        name = (
            member.user.get_full_name()
            or member.user.username
        )

        if member.is_unavailable:
            return f"{name} - INDISPONÍVEL"

        return name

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