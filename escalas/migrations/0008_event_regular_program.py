from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("escalas", "0007_weeklyrotation")]
    operations = [
        migrations.AddField(model_name="event", name="regular_key", field=models.CharField("Identificador da programação regular", max_length=32, blank=True, default="", editable=False)),
        migrations.AddField(model_name="event", name="is_communion", field=models.BooleanField("Santa Ceia do Senhor", default=False)),
        migrations.AddField(model_name="event", name="rehearsal_start_at", field=models.DateTimeField("Horário do ensaio (opcional)", null=True, blank=True)),
    ]
