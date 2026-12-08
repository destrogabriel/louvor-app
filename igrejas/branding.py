from django.db import models


class ChurchLogo(models.Model):
    church = models.OneToOneField(
        "igrejas.Church", on_delete=models.CASCADE, related_name="branding_logo",
    )
    image = models.BinaryField(editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Logo da igreja"
        verbose_name_plural = "Logos das igrejas"
