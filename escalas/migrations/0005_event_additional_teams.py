from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("escalas", "0004_alter_event_is_published"),
        ("equipe", "0005_alter_ministryfunction_category"),
    ]
    operations = [
        migrations.AddField(
            model_name="event",
            name="additional_teams",
            field=models.ManyToManyField(blank=True, related_name="additional_events",
                                         to="equipe.team", verbose_name="Equipes adicionais"),
        ),
    ]
