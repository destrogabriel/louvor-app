from django import forms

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

    def __init__(self, *args, event, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.event = event
        songs = Song.objects.filter(team_id=event.team_id)
        if self.instance.pk:
            # Editar o tom e as observações não troca a música original.
            self.fields["song"].queryset = songs.filter(pk=self.instance.song_id)
            self.fields["song"].disabled = True
        else:
            self.fields["song"].queryset = songs.filter(is_active=True).exclude(
                repertoire_items__event=event
            ).order_by("title", "artist", "pk")
        self.fields["song"].label_from_instance = self.song_label

    @staticmethod
    def song_label(song):
        return f"{song.title} — {song.artist}" if song.artist else song.title

    def clean(self):
        data = super().clean()
        song = data.get("song")
        if song is not None:
            if not data.get("execution_key"):
                data["execution_key"] = song.original_key
            if EventSong.objects.filter(
                event_id=self.instance.event_id, song=song
            ).exclude(pk=self.instance.pk).exists():
                self.add_error("song", "Esta música já está no repertório.")
        return data
