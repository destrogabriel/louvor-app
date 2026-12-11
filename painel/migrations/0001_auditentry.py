from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="AuditEntry",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("actor_id", models.PositiveBigIntegerField(db_index=True)),
                ("actor_name", models.CharField(max_length=150)),
                ("action", models.CharField(choices=[("create", "Criação"), ("update", "Alteração"), ("delete", "Exclusão")], max_length=8)),
                ("target_type", models.CharField(db_index=True, max_length=80)),
                ("target_id", models.PositiveBigIntegerField()),
                ("references", models.JSONField(default=dict)),
                ("changes", models.JSONField(default=list)),
            ],
            options={"verbose_name": "Registro de auditoria", "verbose_name_plural": "Registros de auditoria", "ordering": ["-created_at", "-pk"]},
        ),
    ]
