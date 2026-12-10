"""Normalize Brazilian WhatsApp numbers without guessing or querying providers."""
import re

from django.core.exceptions import ValidationError


# Brazil: country code + DDD + landline (8 digits) or mobile (9 digits).
BR_WHATSAPP_PATTERN = r"55[1-9][0-9](?:[2-5][0-9]{7}|9[0-9]{8})"


def valid_whatsapp_number(value):
    return bool(re.fullmatch(BR_WHATSAPP_PATTERN, value or ""))


def normalize_whatsapp_number(value):
    value = (value or "").strip()
    if not value:
        return ""
    if not re.fullmatch(r"\+?[0-9() .-]+", value):
        raise ValidationError("Informe um número brasileiro com DDD, sem ramal.")
    digits = re.sub(r"[^0-9]", "", value)
    if len(digits) in (10, 11) and not value.startswith("+"):
        digits = "55" + digits
    if not valid_whatsapp_number(digits):
        raise ValidationError("Informe um WhatsApp brasileiro válido com DDD, por exemplo (21) 90000-0000.")
    return digits
