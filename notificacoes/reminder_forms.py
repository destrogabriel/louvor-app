"""Shared account-wide reminder preferences form."""
from django import forms

from .models import ReminderPreference


class ReminderPreferenceForm(forms.ModelForm):
    class Meta:
        model = ReminderPreference
        fields = ["upcoming", "confirmations", "substitutions", "pinned_announcements"]
        labels = {
            "upcoming": "Cultos e ensaios próximos",
            "confirmations": "Confirmações de escala pendentes",
            "substitutions": "Substituições aguardando aprovação",
            "pinned_announcements": "Comunicados importantes não lidos",
        }
        help_texts = {
            "upcoming": "Um lembrete nas 24 horas anteriores ao compromisso.",
            "confirmations": "Um lembrete nas últimas 6 horas se ainda não respondeu à escala.",
            "substitutions": "Para a liderança responsável, após 12 horas de espera enquanto a solicitação estiver aberta.",
            "pinned_announcements": "Após 24 horas de publicação, para avisos fixados ainda não confirmados, por até 7 dias.",
        }
