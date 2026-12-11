from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("escalas", "0006_substitutionrequest"),
        ("equipe", "0007_unavailability_series_id"),
        ("igrejas", "0002_churchlogo"),
    ]
    operations = [
        migrations.CreateModel(
            name="WeeklyRotation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("church", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="weekly_rotation", to="igrejas.church", verbose_name="Igreja")),
                ("worship_team", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.team", verbose_name="Equipe de louvor")),
                ("first_base", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.team", verbose_name="Base da semana inicial")),
                ("second_base", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.team", verbose_name="Outra base")),
                ("anchor_monday", models.DateField(verbose_name="Segunda-feira inicial do rodízio")),
                ('soprano', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Soprano')),
                ('contralto', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Contralto')),
                ('tenor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Tenor')),
                ('minister', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Ministro de louvor')),
                ('guitar', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Guitarra')),
                ('drums', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Bateria')),
                ('keys', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Teclado')),
                ('bass', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Contrabaixo')),
                ('acoustic', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to="equipe.ministryfunction", verbose_name='Violão (opcional)')),
            ],
            options={"verbose_name": "Rodízio semanal", "verbose_name_plural": "Rodízios semanais"},
        ),
    ]
