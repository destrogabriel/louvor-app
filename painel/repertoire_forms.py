from django import forms

from django.utils import timezone

from equipe.permissions import teams_for
from escalas.models import Event
from musicas.models import EventSong, Song


class RepertoireForm(forms.ModelForm):
    class Meta:
        model = EventSong
        fields = ["song", "execution_key", "notes"]
        widgets = {
            "execution_key": forms.TextInput(
                attrs={"placeholder": "Ex.: C, D, F#m, Bb"}
            ),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "execution_key": "Se vazio, será utilizado o tom da biblioteca, se informado."
        }

    def __init__(self, *args, event, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.event = event
        # Uma musica vinculada ao evento pode ser consultada e editada
        # por quem gerencia o evento, mesmo se o vinculo de origem mudar.
        songs = Song.objects.filter(team__church_id=event.team.church_id)
        if self.instance.pk:
            # Editar o tom e as observações não troca a música original.
            self.fields["song"].queryset = songs.filter(pk=self.instance.song_id).select_related("team")
            self.fields["song"].disabled = True
        else:
            # Ao adicionar, o usuario deve ter acesso a equipe de origem.
            # Sem usuario explicito, mantem o escopo original por equipe.
            if user is None:
                songs = songs.filter(team_id=event.team_id)
            else:
                songs = songs.filter(team__in=teams_for(user))
            self.fields["song"].queryset = songs.filter(is_active=True).exclude(
                repertoire_items__event=event
            ).select_related("team").order_by("title", "artist", "pk")
        self.fields["song"].label_from_instance = self.song_label

    @staticmethod
    def song_label(song):
        title = f"{song.title} — {song.artist}" if song.artist else song.title
        return f"{title} ({song.team.name})"

    def clean(self):
        data = super().clean()
        song = data.get("song")
        if song is not None:
            if not data.get("execution_key"):
                data["execution_key"] = song.original_key or ""
            if EventSong.objects.filter(
                event_id=self.instance.event_id, song=song
            ).exclude(pk=self.instance.pk).exists():
                self.add_error("song", "Esta música já está no repertório.")
        return data


class LibraryRepertoireForm(forms.Form):
    event = forms.ModelChoiceField(
        label="Evento",
        queryset=Event.objects.none(),
        empty_label="Selecione o evento",
    )
    execution_key = forms.CharField(
        label="Tom de execução", max_length=12, required=False,
        widget=forms.TextInput(attrs={"placeholder": "Ex.: C, D, F#m, Bb"}),
        help_text="Se vazio, será utilizado o tom da biblioteca, se informado.",
    )
    notes = forms.CharField(
        label="Observações", required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, user, song, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["event"].queryset = (
            Event.objects.filter(
                team__in=teams_for(user, leaders_only=True),
                team__church_id=song.team.church_id,
                status=Event.Status.SCHEDULED,
                end_at__gt=timezone.now(),
            ).exclude(repertoire_items__song_id=song.pk)
            .select_related("team").order_by("start_at", "pk")
        )
        self.fields["event"].label_from_instance = self.event_label

    @staticmethod
    def event_label(event):
        date = timezone.localtime(event.start_at).strftime("%d/%m/%Y %H:%M")
        state = "Publicado" if event.is_published else "Rascunho"
        return f"{date} — {event.title} — {event.team.name} ({state})"
