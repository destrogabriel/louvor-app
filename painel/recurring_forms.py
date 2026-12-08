from django import forms
from django.utils import timezone

from .agenda_forms import EventForm
from .recurrence import MAX_OCCURRENCES, build_occurrences


class RecurringEventForm(EventForm):
    frequency = forms.ChoiceField(
        label="Frequência",
        choices=(
            ("weekly", "Semanal (a cada 7 dias)"),
            ("fortnight", "Quinzenal (a cada 14 dias)"),
            ("monthly", "Mensal (mesmo dia do mês)"),
        ),
        initial="weekly",
        help_text="No modo mensal, se o dia não existir, será usado o último dia daquele mês.",
    )
    occurrences = forms.IntegerField(
        label="Quantidade de eventos",
        min_value=2,
        max_value=MAX_OCCURRENCES,
        initial=4,
        help_text="Inclui o primeiro evento. Mínimo de 2 e máximo de 24.",
    )

    def clean(self):
        data = super().clean()
        self.schedule = []
        start = data.get("start_at")
        end = data.get("end_at")
        frequency = data.get("frequency")
        count = data.get("occurrences")
        if not all((start, end, frequency, count)):
            return data
        if start <= timezone.now():
            self.add_error("start_at", "O primeiro evento deve ocorrer no futuro.")
            return data
        try:
            self.schedule = build_occurrences(
                start, end, frequency, count, timezone.get_current_timezone()
            )
        except (ValueError, OverflowError) as exc:
            raise forms.ValidationError(str(exc)) from exc
        return data
