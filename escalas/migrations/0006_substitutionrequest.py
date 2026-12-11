from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("escalas", "0005_event_additional_teams"),
        ("equipe", "0006_teammember_removed_at"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="SubstitutionRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("reason", models.CharField("Observação (opcional)", blank=True, max_length=300)),
                ("status", models.CharField(choices=[("PENDING", "Aguardando análise"), ("APPROVED", "Aprovada"), ("REJECTED", "Recusada"), ("CANCELLED", "Cancelada")], default="PENDING", max_length=12)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("resolved_at", models.DateTimeField(blank=True, null=True)),
                ("assignment", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="substitution_requests", to="escalas.eventassignment")),
                ("event", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="substitution_requests", to="escalas.event")),
                ("team", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="substitution_requests", to="equipe.team")),
                ("function", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="equipe.ministryfunction")),
                ("requester", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="requested_substitutions", to=settings.AUTH_USER_MODEL)),
                ("replacement", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="received_substitutions", to=settings.AUTH_USER_MODEL)),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="reviewed_substitutions", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "ordering": ["-created_at", "-pk"],
                "verbose_name": "Solicitação de substituição",
                "verbose_name_plural": "Solicitações de substituição",
                "constraints": [models.UniqueConstraint(fields=("assignment",), condition=models.Q(status="PENDING"), name="unique_pending_substitution")],
            },
        ),
    ]
