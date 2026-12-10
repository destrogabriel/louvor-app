from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("usuarios", "0007_teaminvitation_allow_reactivation"),
        ("equipe", "0005_alter_ministryfunction_category"),
    ]

    operations = [
        migrations.CreateModel(
            name="MemberProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("skills", models.ManyToManyField(blank=True, related_name="personal_profiles", to="equipe.ministryfunction", verbose_name="Habilidades pessoais")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="ministry_profile", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="MemberProfilePhoto",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image", models.BinaryField(editable=False)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="ministry_photo", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
