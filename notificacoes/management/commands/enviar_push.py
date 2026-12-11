from collections import Counter
from django.core.management.base import BaseCommand, CommandError
from notificacoes.models import PushSubscription
from notificacoes.push_dispatch import dispatch_device, sender_ready


class Command(BaseCommand):
    help = "Envia novos avisos e lembretes configurados. Execute fora do servidor HTTP."

    def add_arguments(self, parser):
        parser.add_argument("--usuario", help="Restringe ao nome de usuário informado.")
        parser.add_argument("--teste", action="store_true", help="Envia somente um aviso de teste aos dispositivos do usuário.")
        parser.add_argument("--simular", action="store_true", help="Mostra quantidade de dispositivos sem enviar.")

    def handle(self, *args, **options):
        if options["teste"] and not options["usuario"]:
            raise CommandError("O envio de teste exige --usuario.")
        if not sender_ready():
            raise CommandError("Push não configurado, chaves incompatíveis ou dependências ausentes.")
        try:
            import pywebpush  # noqa: F401
        except ImportError:
            raise CommandError("Instale requirements-push.txt primeiro.") from None
        devices = PushSubscription.objects.filter(user__is_active=True)
        if options["usuario"]:
            devices = devices.filter(user__username__iexact=options["usuario"])
        ids = list(devices.order_by("pk").values_list("pk", flat=True))
        if options["simular"]:
            self.stdout.write(f"Dispositivos cadastrados na seleção: {len(ids)}. Nenhum envio realizado.")
            return
        results = Counter(dispatch_device(pk, test=options["teste"]) for pk in ids)
        self.stdout.write(f"Aceitos: {results['sent']} | Sem envio: {results['skipped']} | Expirados: {results['expired']} | Falhas: {results['failed']}")
        if results["failed"]:
            raise CommandError("Existem falhas de envio. Nenhum detalhe privado foi registrado.")
