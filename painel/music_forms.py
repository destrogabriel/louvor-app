from django import forms
from musicas.models import Song


class SongForm(forms.ModelForm):

    class Meta:
        model = Song

        fields = [
            "title",
            "artist",
            "original_key",
            "bpm",
            "youtube_url",
            "chord_url",
            "notes",
            "is_active",
        ]

        widgets = {
            "notes": forms.Textarea(attrs={"rows": 4}),
            "original_key": forms.TextInput(
                attrs={"placeholder": "Ex.: C, D, F#m, Bb"}
            ),
        }

    def __init__(self, *args, team, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.team = team

    def clean(self):
        data = super().clean()

        title = data.get("title")
        artist = data.get("artist", "")

        if title:
            exists = Song.objects.filter(
                team=self.instance.team,
                title__iexact=title,
                artist__iexact=artist
            ).exclude(pk=self.instance.pk).exists()

            if exists:
                self.add_error(
                    "title",
                    "Esta música já está cadastrada na equipe."
                )

        return data