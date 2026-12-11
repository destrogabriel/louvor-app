import re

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
            "chord_key",
            "chord_text",
            "notes",
            "is_active",
        ]

        help_texts = {
            "chord_key": "Tom em que a cifra foi escrita (ex.: C, Bb, F#m). Obrigatório se houver cifra.",
            "chord_text": "Use acordes entre colchetes, por exemplo [C] [G/B] [Am7]. O restante permanece como texto. Insira somente material próprio ou autorizado.",
        }
        widgets = {
            "chord_text": forms.Textarea(attrs={"rows": 9, "placeholder": "[C]  [G/B]  [Am7]  [F]"}),
            "chord_key": forms.TextInput(attrs={"placeholder": "Ex.: C, Bb, F#m"}),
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

        chord_key = data.get("chord_key", "").strip()
        chord_text = data.get("chord_text", "").strip()
        if chord_key and not re.fullmatch(r"[A-G][#b♯♭]?m?", chord_key):
            self.add_error("chord_key", "Informe um tom válido, como C, Bb ou F#m.")
        elif chord_text and not chord_key:
            self.add_error("chord_key", "Informe o tom em que a cifra está escrita.")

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