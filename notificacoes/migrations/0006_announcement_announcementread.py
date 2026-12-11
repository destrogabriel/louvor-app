import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("notificacoes", "0005_alter_eventupdatenotice_kind"),
        ("equipe", "0006_teammember_removed_at"),
        ("igrejas", "0002_churchlogo"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Announcement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=120, verbose_name="Título")),
                ("body", models.TextField(max_length=4000, verbose_name="Comunicado")),
                ("pinned", models.BooleanField(default=False, verbose_name="Fixado")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("archived_at", models.DateTimeField(blank=True, null=True)),
                ("author", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="authored_announcements", to=settings.AUTH_USER_MODEL)),
                ("church", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="announcements", to="igrejas.church")),
                ("team", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="announcements", to="equipe.team")),
            ],
            options={
                "ordering": ["-pinned", "-created_at", "-pk"],
                "indexes": [models.Index(fields=["church", "archived_at", "-created_at"], name="announcement_scope_idx")],
                "verbose_name": "Comunicado", "verbose_name_plural": "Comunicados",
            },
        ),
        migrations.CreateModel(
            name="AnnouncementRead",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("read_at", models.DateTimeField(auto_now_add=True)),
                ("announcement", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="read_receipts", to="notificacoes.announcement")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="announcement_reads", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "constraints": [models.UniqueConstraint(fields=["announcement", "user"], name="unique_announcement_read")],
                "verbose_name": "Leitura de comunicado", "verbose_name_plural": "Leituras de comunicados",
            },
        ),
    ]
