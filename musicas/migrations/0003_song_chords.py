from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("musicas", "0002_eventsong")]
    operations = [
        migrations.AddField(
            model_name="song", name="chord_key",
            field=models.CharField("Tom da cifra", max_length=8, blank=True),
        ),
        migrations.AddField(
            model_name="song", name="chord_text",
            field=models.TextField("Cifra própria ou autorizada", max_length=20000, blank=True),
        ),
    ]
