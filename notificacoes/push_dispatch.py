"""Batch delivery outside HTTP requests. No personal data in notification payloads."""
import json
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from equipe.permissions import teams_for
from escalas.models import EventAssignment
from escalas.publication import own_future_assignments
from .models import EventUpdateNotice, PushDelivery, PushSubscription
from .push_config import config, decode_key, public_key, push_enabled, validate_endpoint
from .views import visible_updates
from .announcements import unread_announcements
from .reminders import reminder_keys, reminder_message


class PushFailure(Exception):
    def __init__(self, status=None):
        self.status = status
        super().__init__("Web Push não aceito pelo provedor.")


def sender_ready():
    if not push_enabled():
        return False
    try:
        private = decode_key(config("LOUVOR_VAPID_PRIVATE_KEY"), 32)
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        key = ec.derive_private_key(int.from_bytes(private, "big"), ec.SECP256R1())
        actual = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return actual == decode_key(public_key(), 65) and config("LOUVOR_VAPID_SUBJECT").startswith("mailto:")
    except (ValueError, ImportError):
        return False


def send_payload(subscription, payload):
    import requests
    from pywebpush import webpush, WebPushException

    class SafeSession(requests.Session):
        def request(self, method, url, *args, **kwargs):
            validate_endpoint(url)
            kwargs["allow_redirects"] = False
            return super().request(method, url, *args, **kwargs)

    try:
        with SafeSession() as session:
            session.trust_env = False
            response = webpush(
                subscription_info={"endpoint": validate_endpoint(subscription.endpoint),
                                   "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth}},
                data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=config("LOUVOR_VAPID_PRIVATE_KEY"),
                vapid_claims={"sub": config("LOUVOR_VAPID_SUBJECT")},
                requests_session=session, timeout=8, ttl=3600,
            )
        if not 200 <= response.status_code < 300:
            raise PushFailure(response.status_code)
    except WebPushException as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        raise PushFailure(status) from None
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise PushFailure() from None


def pending_keys(subscription, now):
    user = subscription.user
    assignments = own_future_assignments(user).filter(member__removed_at__isnull=True).exclude(status=EventAssignment.Status.DECLINED)
    updates = visible_updates(user).filter(read_at__isnull=True, created_at__gte=subscription.created_at)
    seen = set(subscription.deliveries.values_list("notice_key", flat=True))
    # Include currently unread, upcoming assignments, even when a draft was created earlier.
    notices = {f"a:{pk}" for pk in assignments.filter(notice_read__isnull=True).values_list("pk", flat=True)}
    notices.update(f"n:{pk}" for pk in updates.values_list("pk", flat=True))
    bulletins = unread_announcements(user).filter(created_at__gte=subscription.created_at)
    notices.update(f"b:{pk}" for pk in bulletins.values_list("pk", flat=True))
    return notices-seen, reminder_keys(subscription, now, assignments, seen)


@transaction.atomic
def dispatch_device(pk, *, test=False):
    sub = PushSubscription.objects.select_for_update(of=("self",)).select_related("user").filter(pk=pk).first()
    if not sub or not sub.user.is_active or not teams_for(sub.user).exists():
        return "skipped"
    now = timezone.now()
    if not test and sub.next_attempt_at and sub.next_attempt_at > now:
        return "skipped"
    if test:
        notices, reminders = set(), set()
        title = "Notificações ativadas"
        message = "Este aparelho está pronto para receber avisos."
    else:
        notices, reminders = pending_keys(sub, now)
        if not notices and not reminders:
            # A read, response or cancellation may have cleared the work while
            # a previous failed delivery was waiting for its retry.
            if sub.next_attempt_at:
                sub.next_attempt_at = None
                sub.save(update_fields=["next_attempt_at"])
            return "skipped"
        if reminders and notices:
            if all(key.startswith("r:") for key in reminders):
                title = "Novos avisos e lembrete"
                message = "Você tem novos avisos e um compromisso nas próximas 24 horas. Confira o aplicativo."
            else:
                title = "Novos avisos e lembretes"
                message = "Você tem novos avisos e ações pendentes. Confira o aplicativo."
        elif reminders:
            title, message = reminder_message(reminders)
        else:
            # A single category gets a useful, privacy-preserving title. Mixed
            # categories are grouped into one generic notification per device.
            categories = set()
            if any(key.startswith("b:") for key in notices):
                categories.add("announcement")
            if any(key.startswith("a:") for key in notices):
                categories.add("assignment")
            update_ids = [int(key[2:]) for key in notices if key.startswith("n:")]
            if update_ids:
                categories.update(visible_updates(sub.user).filter(pk__in=update_ids)
                                  .order_by().values_list("kind", flat=True).distinct())
            if categories == {"announcement"}:
                title = "Novo comunicado"
                message = "Há um novo comunicado no mural do Louvor APP."
            elif categories == {"assignment"}:
                title = "Você foi escalado no Louvor APP"
                message = "Abra Minhas escalas e informe se poderá participar."
            elif categories == {EventUpdateNotice.Kind.REPERTOIRE}:
                title = "Repertório atualizado"
                message = "Confira as alterações no repertório dos seus compromissos."
            elif categories == {EventUpdateNotice.Kind.EVENT}:
                title = "Programação alterada"
                message = "Confira as mudanças na programação dos seus compromissos."
            elif categories == {EventUpdateNotice.Kind.DECLINED}:
                title = "Escala recusada"
                message = "Confira a vaga na escala da sua equipe."
            elif categories == {EventUpdateNotice.Kind.REMOVED}:
                title = "Escala alterada"
                message = "Sua escala foi atualizada. Confira seus avisos."
            elif categories == {EventUpdateNotice.Kind.SUBSTITUTION}:
                title = "Substituição de escala"
                message = "Confira suas solicitações de substituição no Louvor APP."
            else:
                title = "Atualização importante no Louvor APP"
                message = "Abra Avisos para conferir as novidades."
    try:
        send_payload(sub, {"title": title, "body": message,
                           "kind": "test" if test else "updates"})
    except PushFailure as exc:
        if exc.status in {404, 410}:
            sub.delete()
            return "expired"
        sub.next_attempt_at = now + timedelta(minutes=15)
        sub.save(update_fields=["next_attempt_at"])
        return "failed"
    if sub.next_attempt_at:
        sub.next_attempt_at = None
        sub.save(update_fields=["next_attempt_at"])
    if not test:
        PushDelivery.objects.bulk_create([
            PushDelivery(subscription=sub, notice_key=key) for key in sorted(notices | reminders)
        ], ignore_conflicts=True, batch_size=200)
    return "sent"
