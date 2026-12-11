import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def protect_preference_table(apps, schema_editor):
    # Supabase can expose public tables through PostgREST. Django's table
    # owner continues to have access; API roles receive no direct access.
    if schema_editor.connection.vendor != "postgresql":
        return
    table = schema_editor.quote_name(apps.get_model("notificacoes", "ReminderPreference")._meta.db_table)
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        cursor.execute(f"REVOKE ALL ON TABLE {table} FROM PUBLIC")
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN (%s, %s)", ["anon", "authenticated"])
        for (role,) in cursor.fetchall():
            cursor.execute(f"REVOKE ALL ON TABLE {table} FROM {schema_editor.quote_name(role)}")


class Migration(migrations.Migration):
    dependencies = [
        ("notificacoes", "0006_announcement_announcementread"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReminderPreference",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("upcoming", models.BooleanField(default=True)),
                ("confirmations", models.BooleanField(default=True)),
                ("substitutions", models.BooleanField(default=True)),
                ("pinned_announcements", models.BooleanField(default=True)),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                               related_name="reminder_preference", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "Preferência de lembretes", "verbose_name_plural": "Preferências de lembretes"},
        ),
        migrations.RunPython(protect_preference_table, migrations.RunPython.noop),
        migrations.AddField(model_name="pushcronstate", name="last_run_at",
                            field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="pushcronstate", name="last_run_summary",
                            field=models.JSONField(default=dict, blank=True)),
    ]
