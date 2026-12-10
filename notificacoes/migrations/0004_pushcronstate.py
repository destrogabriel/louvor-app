from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notificacoes", "0003_pushsubscription_pushdelivery")]
    operations = [
        migrations.CreateModel(
            name="PushCronState",
            fields=[
                ("id", models.PositiveSmallIntegerField(primary_key=True, serialize=False)),
                ("lease_until", models.DateTimeField(blank=True, null=True)),
                ("last_device_id", models.PositiveBigIntegerField(default=0)),
            ],
        ),
    ]
