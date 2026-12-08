from django import forms
from django.utils import timezone

from equipe.models import TeamMember


def own_memberships(user):
    return TeamMember.objects.filter(
        user=user,
        user__is_active=True,
        is_active=True,
        team__is_active=True,
        team__church__is_active=True,
    )


class MembershipChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.team.name} - {obj.team.church.name}"


class AvailabilityForm(forms.Form):
    member = MembershipChoiceField(
        label="Equipe",
        queryset=TeamMember.objects.none(),
    )
    start_date = forms.DateField(
        label="Data inicial",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    end_date = forms.DateField(
        label="Data final",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].queryset = own_memberships(user).select_related(
            "team__church"
        ).order_by("team__name", "team__church__name", "pk")
        today = timezone.localdate()
        for name in ("start_date", "end_date"):
            self.fields[name].widget.attrs["min"] = today.isoformat()
            self.fields[name].initial = today

    def clean(self):
        data = super().clean()
        start = data.get("start_date")
        end = data.get("end_date")
        if start and start < timezone.localdate():
            self.add_error("start_date", "Informe a data de hoje ou uma data futura.")
        if start and end and end < start:
            self.add_error("end_date", "A data final não pode ser anterior à inicial.")
        return data
