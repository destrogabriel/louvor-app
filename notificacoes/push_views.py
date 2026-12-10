"""Only authenticated, CSRF-protected, self-service device registrations."""
import json
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from equipe.permissions import teams_for
from .models import PushSubscription
from .push_config import SESSION_KEY, endpoint_hash, parse_subscription, push_enabled, validate_endpoint


def error(message, status=400):
    return JsonResponse({"ok": False, "message": message}, status=status)


@login_required
@never_cache
@require_POST
@csrf_protect
def push_device(request):
    if len(request.body) > 8192:
        return error("Solicitação muito grande.", 413)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError()
        action = data.get("action")
        if action in {"disable", "status"}:
            digest = endpoint_hash(validate_endpoint(data.get("endpoint")))
            device = PushSubscription.objects.filter(user=request.user, endpoint_hash=digest)
            if action == "status":
                current = device.first()
                enabled = bool(push_enabled() and current)
                if enabled:
                    request.session[SESSION_KEY] = current.pk
                return JsonResponse({"ok": True, "enabled": enabled})
            device.delete()
            request.session.pop(SESSION_KEY, None)
            return JsonResponse({"ok": True, "enabled": False})
        if action != "enable":
            raise ValueError()
        info = parse_subscription(data.get("subscription"))
    except (ValueError, TypeError, UnicodeError, AttributeError):
        return error("Inscrição inválida ou navegador não suportado.")
    if not push_enabled():
        return error("Notificações push ainda não foram habilitadas.", 503)
    if not request.user.is_active or not teams_for(request.user).exists():
        return error("É necessário possuir vínculo ativo com uma equipe.", 403)
    with transaction.atomic():
        locked_user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
        if not locked_user.is_active or not teams_for(locked_user).exists():
            return error("É necessário possuir vínculo ativo com uma equipe.", 403)
        digest = info.pop("endpoint_hash")
        devices = PushSubscription.objects.filter(user=request.user)
        existing = PushSubscription.objects.filter(endpoint_hash=digest).first()
        if existing is None and devices.count() >= 10:
            return error("Limite de 10 dispositivos. Desative um dispositivo antes de adicionar outro.", 409)
        device, _ = PushSubscription.objects.get_or_create(endpoint_hash=digest, defaults={"user": request.user, **info})
        if device.user_id != request.user.pk:
            return error("Este dispositivo está registrado em outra conta. Desative as notificações nas configurações do navegador antes de tentar novamente.", 409)
        if device.p256dh != info["p256dh"] or device.auth != info["auth"]:
            device.p256dh = info["p256dh"]
            device.auth = info["auth"]
            device.next_attempt_at = None
            device.save(update_fields=["p256dh", "auth", "next_attempt_at"])
        request.session[SESSION_KEY] = device.pk
    return JsonResponse({"ok": True, "enabled": True})
