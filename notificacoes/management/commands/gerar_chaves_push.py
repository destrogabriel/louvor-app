"""Generate one VAPID key pair locally. Do not regenerate on each deploy."""
import base64
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Gera um par VAPID; guarde a chave privada fora do Git e não compartilhe."

    def handle(self, *args, **options):
        try:
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        except ImportError:
            raise CommandError("Instale requirements-push.txt primeiro.") from None
        key = ec.generate_private_key(ec.SECP256R1())
        encode = lambda value: base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")
        public = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        private = key.private_numbers().private_value.to_bytes(32, "big")
        self.stdout.write("LOUVOR_VAPID_PUBLIC_KEY=" + encode(public))
        self.stdout.write("LOUVOR_VAPID_PRIVATE_KEY=" + encode(private))
        self.stdout.write("Guarde este par uma única vez. Não envie a chave privada em mensagens ou commits.")
