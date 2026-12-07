from django import forms

from equipe.models import TeamMember, MinistryFunction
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

        self.fields["member"].queryset = (
            TeamMember.objects.filter(
                team=event.team,
                is_active=True,
                user__is_active=True
            ).select_related("user")
        )

        self.fields["function"].queryset = (
            MinistryFunction.objects.filter(
                is_active=True
            )
        )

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