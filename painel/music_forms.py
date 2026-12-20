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

    def __init__(self, *args, team, creation_only=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.team = team
        if creation_only:
            self.fields.pop("is_active", None)
            self.instance.is_active = True

    def clean(self):
        data = super().clean()

        title = data.get("title")
        artist = data.get("artist", "")

        if title and (not self.instance.pk or {"title", "artist"} & set(self.changed_data)):
            # Existing duplicates are preserved, not silently merged.
            exists = Song.objects.filter(
                team__church_id=self.instance.team.church_id,
                title__iexact=title,
                artist__iexact=artist
            ).exclude(pk=self.instance.pk).exists()

            if exists:
                self.add_error(
                    "title",
                    "Esta música já está cadastrada na biblioteca desta igreja."
                )

        return data
