from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from equipe.models import MinistryFunction


FUNCOES = {
    "INSTRUMENT": (
        "Bateria", "Baixo", "Violão", "Guitarra", "Teclado", "Piano",
        "Percussão", "Saxofone",
    ),
    "VOCAL": (
        "Soprano", "Mezzo-soprano", "Contralto", "Tenor", "Barítono",
        "Baixo vocal", "Backing vocal", "Vocal principal",
    ),
    "TECHNICAL": (
        "Sonoplastia", "Projeção", "Iluminação", "Transmissão",
        "Operador de letras",
    ),
    "MINISTRY": (
        "Ministro de louvor", "Diretor musical", "Regente", "Dirigente",
        "Auxiliar de palco",
    ),
}


class Command(BaseCommand):
    help = "Cadastra as funções iniciais do Louvor App sem alterar registros existentes."

    def handle(self, *args, **options):
        choices = dict(MinistryFunction._meta.get_field("category").flatchoices)
        missing = set(FUNCOES) - set(choices)
        if missing:
            raise CommandError(
                "Categorias ausentes em MinistryFunction: "
                + ", ".join(sorted(missing))
                + ". Confira equipe/models.py antes de executar."
            )

        created_names = []
        existing_names = []

        with transaction.atomic():
            for category, names in FUNCOES.items():
                for name in names:
                    if MinistryFunction.objects.filter(name__iexact=name).exists():
                        existing_names.append(name)
                        continue

                    _, created = MinistryFunction.objects.get_or_create(
                        name=name,
                        defaults={"category": category, "is_active": True},
                    )
                    if created:
                        created_names.append(name)
                    else:
                        existing_names.append(name)

        for name in created_names:
            self.stdout.write(self.style.SUCCESS(f"Criada: {name}"))
        for name in existing_names:
            self.stdout.write(f"Preservada: {name}")

        self.stdout.write(self.style.SUCCESS(
            f"Concluído: {len(created_names)} criada(s), "
            f"{len(existing_names)} já existente(s) preservada(s)."
        ))
