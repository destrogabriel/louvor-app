from io import BytesIO
import warnings

from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError


class ChurchLogoForm(forms.Form):
    logo = forms.FileField(
        label="Logo da igreja",
        help_text="PNG, JPEG ou WebP. Até 2 MB. A imagem será ajustada para até 384 × 384 pixels.",
        widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
    )

    def clean_logo(self):
        uploaded = self.cleaned_data["logo"]
        if uploaded.size > 2 * 1024 * 1024:
            raise forms.ValidationError("A imagem deve ter até 2 MB.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(uploaded.read()), formats=["PNG", "JPEG", "WEBP"]) as source:
                    if source.width > 4096 or source.height > 4096 or source.width * source.height > 16_000_000:
                        raise forms.ValidationError("A imagem deve ter no máximo 4096 × 4096 pixels e até 16 megapixels.")
                    if getattr(source, "is_animated", False):
                        raise forms.ValidationError("Envie uma imagem estática, sem animação.")
                    source.load()
                    image = ImageOps.exif_transpose(source).convert("RGBA")
                    image.thumbnail((384, 384), Image.Resampling.LANCZOS)
                    # Cria uma imagem nova sem metadados do arquivo enviado.
                    clean = Image.new("RGBA", image.size)
                    clean.paste(image)
                    output = BytesIO()
                    clean.save(output, format="PNG", optimize=True)
                    return output.getvalue()
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise forms.ValidationError("Imagem inválida. Envie um arquivo PNG, JPEG ou WebP válido.")
