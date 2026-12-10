from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("usuarios", "0006_teaminvitation_share_last_sent_at_and_more")]

    operations = [
        migrations.AddField(
            model_name="teaminvitation",
            name="allow_reactivation",
            field=models.BooleanField(default=False, editable=False),
        ),
    ]
