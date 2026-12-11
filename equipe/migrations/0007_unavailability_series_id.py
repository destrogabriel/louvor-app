from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("equipe", "0006_teammember_removed_at")]
    operations = [
        migrations.AddField(
            model_name="unavailability", name="series_id",
            field=models.UUIDField("Série semanal", null=True, blank=True, editable=False, db_index=True),
        ),
    ]
