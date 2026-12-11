from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("notificacoes", "0004_pushcronstate")]
    operations = [
        migrations.AlterField(
            model_name="eventupdatenotice", name="kind",
            field=models.CharField(max_length=16, choices=[
                ("EVENT", "Programação alterada"), ("REPERTOIRE", "Repertório atualizado"),
                ("REMOVED", "Escala alterada"), ("SUBSTITUTION", "Substituição de escala"),
            ]),
        ),
    ]
