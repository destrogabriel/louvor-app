"""Optional Web Push configuration, read after Django has loaded the .env."""
import os
import base64
import hashlib
import re
from urllib.parse import urlsplit


SESSION_KEY = "louvor_push_subscription_id"


def config(name):
    from django.conf import settings
    return str(getattr(settings, name, os.getenv(name, ""))).strip()


def public_key():
    return config("LOUVOR_VAPID_PUBLIC_KEY")


def decode_key(value, size):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value) or len(value) > 100:
        raise ValueError("Chave inválida.")
    raw = base64.urlsafe_b64decode(value.rstrip("=") + "=" * (-len(value.rstrip("=")) % 4))
    if len(raw) != size or (size == 65 and raw[0] != 4):
        raise ValueError("Chave inválida.")
    return raw


def push_enabled():
    if config("LOUVOR_PUSH_ENABLED").lower() != "true":
        return False
    try:
        decode_key(public_key(), 65)
    except (ValueError, TypeError):
        return False
    return True


def validate_endpoint(endpoint):
    # Only HTTPS endpoints from explicitly supported push providers. No arbitrary URLs.
    if not isinstance(endpoint, str) or len(endpoint) > 2048 or not re.fullmatch(r"[\x21-\x7e]+", endpoint):
        raise ValueError("Endereço inválido.")
    if "\\" in endpoint or "%" in endpoint:
        raise ValueError("Endereço inválido.")
    url = urlsplit(endpoint)
    host = url.hostname or ""
    if url.scheme != "https" or url.netloc != host or url.query or url.fragment:
        raise ValueError("Endereço inválido.")
    path = url.path
    if not re.fullmatch(r"/[A-Za-z0-9_~./:+\-=]+", path) or ".." in path or "//" in path:
        raise ValueError("Endereço inválido.")
    accepted = (
        (host == "fcm.googleapis.com" and path.startswith("/fcm/send/") and len(path) > len("/fcm/send/"))
        or (host == "updates.push.services.mozilla.com" and path.startswith("/wpush/v2/"))
        or (host == "web.push.apple.com" or host.endswith(".push.apple.com"))
        or (host.endswith(".notify.windows.com") and path.startswith("/"))
    )
    if not accepted:
        raise ValueError("Serviço de notificações não suportado.")
    return endpoint


def endpoint_hash(endpoint):
    return hashlib.sha256(endpoint.encode("ascii")).hexdigest()


def parse_subscription(value):
    if not isinstance(value, dict) or not isinstance(value.get("keys"), dict):
        raise ValueError("Inscrição inválida.")
    endpoint = validate_endpoint(value.get("endpoint"))
    p256dh, auth = value["keys"].get("p256dh"), value["keys"].get("auth")
    decode_key(p256dh, 65)
    decode_key(auth, 16)
    return {"endpoint": endpoint, "endpoint_hash": endpoint_hash(endpoint),
            "p256dh": p256dh.rstrip("="), "auth": auth.rstrip("=")}
