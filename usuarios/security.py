from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from unicodedata import normalize

from .models import PasswordResetLimit


@transaction.atomic
def allow_password_reset(email):

    hour = int(timezone.now().timestamp()) // 3600

    email = normalize("NFKC", email.strip()).casefold()

    email_key = salted_hmac(
        "louvor.password_reset",
        email,
        algorithm="sha256"
    ).hexdigest()

    global_limit, _ = (
        PasswordResetLimit.objects
        .select_for_update()
        .get_or_create(
            hour=hour,
            scope="global"
        )
    )

    if global_limit.attempts >= 20:
        return False

    email_limit, _ = (
        PasswordResetLimit.objects
        .select_for_update()
        .get_or_create(
            hour=hour,
            scope=email_key
        )
    )

    if email_limit.attempts >= 3:
        return False

    global_limit.attempts += 1
    email_limit.attempts += 1

    global_limit.save(update_fields=["attempts"])
    email_limit.save(update_fields=["attempts"])

    PasswordResetLimit.objects.filter(
        hour__lt=hour - 48
    ).delete()

    return True