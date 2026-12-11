from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("usuarios", "0009_membercontact")]
    operations = [
        migrations.AddField(
            model_name="memberprofile", name="status",
            field=models.CharField("Status", max_length=150, blank=True, default=""),
        ),
    ]
