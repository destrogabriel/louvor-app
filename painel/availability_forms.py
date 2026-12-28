from datetime import timedelta

from django import forms
from django.utils import timezone

from equipe.models import TeamMember, Unavailability


def own_memberships(user):
    return TeamMember.objects.filter(
        user=user, user__is_active=True, is_active=True, removed_at__isnull=True,
        team__is_active=True, team__church__is_active=True,
    )


WEEKDAYS = tuple(enumerate(("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")))
MAX_RECURRING_DAYS = 366


def recurring_dates(start, end, weekdays):
    """Inclusive, bounded by the form before expanding the occurrences."""
    return [start + timedelta(days=i) for i in range((end - start).days + 1)
            if (start + timedelta(days=i)).weekday() in weekdays]


class AvailabilityForm(forms.Form):
    mode = forms.ChoiceField(
        label="Quando?", widget=forms.RadioSelect, initial="single",
        choices=(("single", "Um dia"), ("range", "Período"), ("weekly", "Semanal")),
    )
    member = forms.ChoiceField(label="Equipe")
    start_date = forms.DateField(label="Data inicial",
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    end_date = forms.DateField(label="Data final", required=False,
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}))
    weekdays = forms.TypedMultipleChoiceField(
        label="Dias da semana", choices=WEEKDAYS, coerce=int,
        required=False, widget=forms.CheckboxSelectMultiple,
    )
    shift = forms.ChoiceField(label="Turno", choices=Unavailability.Shift.choices,
                              widget=forms.RadioSelect, initial=Unavailability.Shift.FULL)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.memberships = list(own_memberships(user).select_related(
            "team__church"
        ).order_by("team__name", "team__church__name", "pk"))
        choices = [(str(m.pk), str(m.team)) for m in self.memberships]
        if len(choices) == 1:
            self.fields["member"].initial = choices[0][0]
            self.fields["member"].widget = forms.HiddenInput()
        elif choices:
            choices = [("", "Selecione a equipe"), ("all", "Todas as minhas equipes"), *choices]
        self.fields["member"].choices = choices
        today = timezone.localdate()
        for name in ("start_date", "end_date"):
            self.fields[name].widget.attrs["min"] = today.isoformat()
            self.fields[name].initial = today
        if self.is_bound:
            # Older open forms sent dates and optional weekdays without a mode or shift.
            self.data = self.data.copy()
            self.data.setdefault("mode", "weekly" if self.data.get("weekdays") else "range")
            self.data.setdefault("shift", Unavailability.Shift.FULL)
            if self.data.get("mode") == "single":
                self.data.pop("end_date", None)
            if self.data.get("mode") != "weekly":
                self.data.pop("weekdays", None)

    def clean(self):
        data = super().clean()
        mode = data.get("mode")
        if "member" in data:
            data["member_ids"] = [m.pk for m in self.memberships] if data["member"] == "all" else [int(data["member"])]
        start = data.get("start_date")
        if start and start < timezone.localdate():
            self.add_error("start_date", "Informe a data de hoje ou uma data futura.")
        if mode == "single":
            data["end_date"] = start
            return data
        end = data.get("end_date")
        if not end and "end_date" not in self.errors:
            self.add_error("end_date", "Informe a data final.")
        if start and end and end < start:
            self.add_error("end_date", "A data final não pode ser anterior à inicial.")
        if mode == "weekly":
            weekdays = data.get("weekdays")
            if not weekdays and "weekdays" not in self.errors:
                self.add_error("weekdays", "Escolha pelo menos um dia da semana.")
            if weekdays and start and end and end >= start:
                if (end - start).days + 1 > MAX_RECURRING_DAYS:
                    self.add_error("end_date", "A recorrência pode abranger até 366 dias.")
                else:
                    days = recurring_dates(start, end, set(weekdays))
                    if not days:
                        self.add_error("weekdays", "Nenhum dos dias selecionados ocorre neste intervalo.")
                    data["occurrences"] = days
        return data
