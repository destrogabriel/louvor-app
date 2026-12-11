from io import BytesIO

from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError

from equipe.models import MinistryFunction
from usuarios.models import MemberProfile

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000
PHOTO_SIZE = (320, 320)


def personal_skills():
    return MinistryFunction.objects.filter(
        is_active=True,
        category__in=(MinistryFunction.Category.INSTRUMENT, MinistryFunction.Category.VOCAL),
    ).order_by("category", "name", "pk")


def clean_photo(upload):
    if upload.size > MAX_PHOTO_BYTES:
        raise forms.ValidationError("Escolha uma imagem de até 5 MB.")
    try:
        with Image.open(upload) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise forms.ValidationError("Use uma imagem JPG, PNG ou WebP.")
            if source.width * source.height > MAX_PIXELS:
                raise forms.ValidationError("A imagem é muito grande. Reduza sua resolução e tente novamente.")
            if getattr(source, "is_animated", False):
                raise forms.ValidationError("Escolha uma foto sem animação.")
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image = ImageOps.fit(image, PHOTO_SIZE, method=Image.Resampling.LANCZOS)
            # Re-encode pixels only: no EXIF, location, ICC, or original filename.
            rgb = Image.new("RGB", PHOTO_SIZE, "white")
            rgb.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            rgb.save(output, format="JPEG", quality=85, optimize=True)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise forms.ValidationError("Não foi possível ler a foto. Escolha uma imagem válida.") from exc


class PersonalProfileForm(forms.Form):
    status = forms.CharField(
        label="Meu status", required=False, max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Escreva uma frase sobre você"}),
        help_text="Opcional, até 150 caracteres. Visível no perfil aos integrantes autorizados da sua igreja.",
    )
    instruments = forms.ModelMultipleChoiceField(
        label="Instrumentos que toco", queryset=MinistryFunction.objects.none(),
        required=False, widget=forms.CheckboxSelectMultiple,
    )
    voices = forms.ModelMultipleChoiceField(
        label="Classificação vocal", queryset=MinistryFunction.objects.none(),
        required=False, widget=forms.CheckboxSelectMultiple,
    )
    photo = forms.FileField(
        label="Foto de perfil", required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="Opcional. JPG, PNG ou WebP, até 5 MB. A foto ficará visível aos integrantes da sua igreja.",
    )
    remove_photo = forms.BooleanField(label="Remover minha foto atual", required=False)

    def __init__(self, *args, actor, has_photo=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["instruments"].queryset = personal_skills().filter(category=MinistryFunction.Category.INSTRUMENT)
        self.fields["voices"].queryset = personal_skills().filter(category=MinistryFunction.Category.VOCAL)
        if not self.is_bound:
            self.initial["status"] = MemberProfile.objects.filter(user=actor).values_list("status", flat=True).first() or ""
            current = personal_skills().filter(personal_profiles__user=actor).values_list("pk", flat=True)
            ids = list(current)
            self.initial["instruments"] = ids
            self.initial["voices"] = ids
        if not has_photo:
            self.fields.pop("remove_photo")

    def clean_photo(self):
        upload = self.cleaned_data.get("photo")
        return clean_photo(upload) if upload else None

    def clean(self):
        data = super().clean()
        if data.get("photo") and data.get("remove_photo"):
            self.add_error("photo", "Escolha entre enviar uma nova foto ou remover a atual.")
        return data
