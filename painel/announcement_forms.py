from django import forms

from notificacoes.announcements import announcement_teams
from igrejas.models import Church
from notificacoes.models import Announcement


class AnnouncementForm(forms.Form):
    audience = forms.ChoiceField(label="Destinatários", choices=())
    title = forms.CharField(label="Título", max_length=120)
    body = forms.CharField(label="Comunicado", max_length=4000,
                           widget=forms.Textarea(attrs={"rows": 7}),
                           help_text="Até 4.000 caracteres. O texto será exibido exatamente como publicado.")
    pinned = forms.BooleanField(label="Fixar no mural", required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        teams = announcement_teams(user, leaders_only=True)
        choices = [("", "Selecione os destinatários")]
        if user.is_superuser:
            churches = Church.objects.filter(pk__in=teams.order_by().values("church_id"))
            choices.extend((f"church:{church.pk}", f"Toda a igreja — {church.name}") for church in churches)
        choices.extend((f"team:{team.pk}", f"{team.name} — {team.church.name}")
                       for team in teams.select_related("church").order_by("church__name", "name", "pk"))
        self.fields["audience"].choices = choices

    def clean_audience(self):
        scope, pk = self.cleaned_data["audience"].split(":", 1)
        teams = announcement_teams(self.user, leaders_only=True)
        if scope == "team":
            team = teams.select_related("church").filter(pk=pk).first()
            if team:
                return team.church, team
        elif scope == "church" and self.user.is_superuser:
            church = Church.objects.filter(pk=pk, pk__in=teams.order_by().values("church_id")).first()
            if church:
                return church, None
        raise forms.ValidationError("Você não tem permissão para publicar para esses destinatários.")

    def save(self):
        church, team = self.cleaned_data["audience"]
        return Announcement.objects.create(church=church, team=team, author=self.user,
                                           title=self.cleaned_data["title"], body=self.cleaned_data["body"],
                                           pinned=self.cleaned_data["pinned"])
