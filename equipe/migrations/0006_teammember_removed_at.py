from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("equipe", "0005_alter_ministryfunction_category")]
    operations = [
        migrations.AddField(
            model_name="teammember", name="removed_at",
            field=models.DateTimeField("Removido em", null=True, blank=True, editable=False),
        ),
    ]
