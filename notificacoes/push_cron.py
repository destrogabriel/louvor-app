"""Bounded, authenticated cloud scheduler. Delivery remains in push_dispatch."""
from collections import Counter
from datetime import timedelta
from importlib.util import find_spec
import hmac
import logging
import re
from time import monotonic

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import PushCronState, PushSubscription
from .push_config import config
from .push_dispatch import dispatch_device, sender_ready

logger = logging.getLogger(__name__)
MAX_DEVICES = 25
SOFT_BUDGET_SECONDS = 10
LEASE_SECONDS = 90
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43,128}")


def cron_token():
    token = config("LOUVOR_PUSH_CRON_TOKEN")
    if config("LOUVOR_PUSH_CRON_ENABLED").lower() == "true" and TOKEN_PATTERN.fullmatch(token):
        return token
    return None


def sender_available():
    return sender_ready() and find_spec("pywebpush") is not None


def claim_run(now):
    # Atomic UPDATE is the cross-worker lease; a crashed request releases by expiry.
    PushCronState.objects.get_or_create(pk=1)
    return bool(PushCronState.objects.filter(pk=1).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=now)
    ).update(lease_until=now + timedelta(seconds=LEASE_SECONDS)))


def device_ids(cursor, now):
    eligible = PushSubscription.objects.filter(user__is_active=True).filter(
        Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)
    ).order_by("pk").values_list("pk", flat=True)
    ids = list(eligible.filter(pk__gt=cursor)[:MAX_DEVICES])
    if len(ids) < MAX_DEVICES:
        ids.extend(eligible.filter(pk__lte=cursor)[:MAX_DEVICES - len(ids)])
    return ids


def run_batch(now):
    start = monotonic()
    cursor = PushCronState.objects.values_list("last_device_id", flat=True).get(pk=1)
    ids = device_ids(cursor, now)
    counts = Counter()
    checked = 0
    for pk in ids:
        if monotonic() - start >= SOFT_BUDGET_SECONDS:
            break
        try:
            # Existing row lock, membership check, retries and deduplication.
            result = dispatch_device(pk)
        except Exception:
            # Do not log exception details (providers may include endpoint secrets).
            logger.warning("Cloud push: unexpected device processing failure.")
            result = "failed"
        counts[result] += 1
        checked += 1
        # Store progress after each device, outside its delivery transaction.
        PushCronState.objects.filter(pk=1).update(last_device_id=pk)
    return {"checked": checked, "sent": counts["sent"], "skipped": counts["skipped"],
            "expired": counts["expired"], "failed": counts["failed"],
            "budget_reached": checked < len(ids), "batch_limit_reached": len(ids) == MAX_DEVICES}


@csrf_exempt  # Machine-only bearer authentication; no session/cookie authorization.
@never_cache
@require_POST
def push_cron(request):
    token = cron_token()
    if token is None:
        return JsonResponse({"ok": False, "status": "disabled"}, status=404)
    if not request.is_secure():
        return JsonResponse({"ok": False, "status": "https_required"}, status=403)
    header = request.headers.get("Authorization", "")
    supplied = header[7:] if header.startswith("Bearer ") else ""
    if not TOKEN_PATTERN.fullmatch(supplied) or not hmac.compare_digest(supplied, token):
        return JsonResponse({"ok": False, "status": "forbidden"}, status=403)
    if not sender_available():
        return JsonResponse({"ok": False, "status": "sender_unavailable"}, status=503)
    now = timezone.now()
    if not claim_run(now):
        return JsonResponse({"ok": True, "status": "busy_or_recent"})
    result = run_batch(now)
    # Only aggregate operational data, never endpoints or user identifiers.
    PushCronState.objects.filter(pk=1).update(last_run_at=timezone.now(), last_run_summary=result)
    logger.info("Cloud push: checked=%s sent=%s skipped=%s expired=%s failed=%s",
                result["checked"], result["sent"], result["skipped"], result["expired"], result["failed"])
    return JsonResponse({"ok": not result["failed"], "status": "completed", **result},
                        status=502 if result["failed"] else 200)
