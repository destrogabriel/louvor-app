"""Regular weekly service slots, independent of the database and Django."""
import re
from datetime import date, datetime, time, timedelta

from .rotation_logic import regular_teams

DEFAULTS = {
    "friday_start": time(19), "friday_end": time(21),
    "youth_start": time(19), "youth_end": time(21),
    "ebd_start": time(9), "ebd_end": time(11, 30),
    "evening_start": time(18), "evening_end": time(20),
    "rehearsal_minutes": 60,
}
SLOTS = (
    ("friday", 4, "Culto de Ensino da Palavra"),
    ("youth", 5, "Culto Geral de Jovens"),
    ("ebd", 6, "EBD"),
    ("evening", 6, "Culto de Louvor e Adoração"),
)


REHEARSAL_SLOTS = ("youth", "evening")
# These expressions also run in the event form and in the overlap query.
EBD_TITLE = r"(^|[^a-z0-9])(ebd|escola b[ií]blica dominical)([^a-z0-9]|$)"
YOUTH_TITLE = r"(^|[^a-z0-9])culto (geral )?(de|dos) jovens([^a-z0-9]|$)"


def service_slot(key, title, start, communion=False):
    """Prefer the recurrence identifier. Recognize individual services by local date and title."""
    if key:
        return key.rsplit(":", 1)[-1]
    if re.search(EBD_TITLE, title, re.I) or (
        communion and start.weekday() == 6 and start.day <= 7 and start.hour < 12
    ):
        return "ebd"
    if re.search(YOUTH_TITLE, title, re.I):
        return "youth"
    if start.weekday() == 4 and title.casefold() in ("culto de ensino", "culto de ensino da palavra"):
        return "friday"
    if start.weekday() == 6 and title.casefold() == "culto de louvor e adoração":
        return "evening"
    return ""


def skips_rehearsal(event_type, start, key, title, communion):
    return event_type == "SERVICE" and (
        start.weekday() == 4 or service_slot(key, title, start, communion) in ("ebd", "friday")
    )


def default_program_settings():
    """Serializable defaults; existing churches need no backfill."""
    return {**{k: v if isinstance(v, int) else v.strftime("%H:%M") for k, v in DEFAULTS.items()},
            **{f"{slot}_title": title for slot, _, title in SLOTS}}


def monthly_services(month, settings, anchor, worship, first_base, second_base):
    day = month.replace(day=1)
    following = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    while day < following:
        for slot, weekday, title in SLOTS:
            if day.weekday() != weekday or (slot == "youth" and not 8 <= day.day <= 14):
                continue
            communion = (slot == "friday" and 15 <= day.day <= 21) or (slot == "ebd" and day.day <= 7)
            start = datetime.combine(day, settings[f"{slot}_start"])
            end = datetime.combine(day, settings[f"{slot}_end"])
            rehearsal = None
            if slot in REHEARSAL_SLOTS and settings["rehearsal_minutes"]:
                rehearsal = start - timedelta(minutes=settings["rehearsal_minutes"])
            yield {"key": f"{day.isoformat()}:{slot}", "title": settings.get(f"{slot}_title") or title,
                   "start": start, "end": end, "rehearsal": rehearsal,
                   "communion": communion, "teams": regular_teams(day, anchor, worship, first_base, second_base, slot=slot)}
        day += timedelta(days=1)
