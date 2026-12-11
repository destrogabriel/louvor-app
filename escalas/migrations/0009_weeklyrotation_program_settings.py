from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("escalas", "0008_event_regular_program")]
    operations = [
        migrations.AddField(model_name="weeklyrotation", name="program_settings",
                            field=models.JSONField("Programação recorrente", default=dict, blank=True)),
    ]
