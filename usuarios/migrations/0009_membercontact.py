from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def protect_contact_table(apps, schema_editor):
    # Supabase/PostgreSQL: direct Django access as table owner; no client API access.
    # SQLite tests and non-PostgreSQL databases have no PostgreSQL roles or RLS.
    if schema_editor.connection.vendor != "postgresql":
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("ALTER TABLE usuarios_membercontact ENABLE ROW LEVEL SECURITY")
        cursor.execute("REVOKE ALL ON TABLE usuarios_membercontact FROM PUBLIC")
        cursor.execute("SELECT rolname FROM pg_roles WHERE rolname IN ('anon', 'authenticated', 'service_role')")
        for (role,) in cursor.fetchall():
            cursor.execute("REVOKE ALL ON TABLE usuarios_membercontact FROM " + schema_editor.quote_name(role))


class Migration(migrations.Migration):
    dependencies = [("usuarios", "0008_memberprofile_memberprofilephoto")]
    operations = [
        migrations.CreateModel(
            name="MemberContact",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("whatsapp_number", models.CharField(max_length=13, verbose_name="WhatsApp")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="private_contact", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.RunPython(protect_contact_table, migrations.RunPython.noop),
    ]
