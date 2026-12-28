"""Regular weekly service slots, independent of the database and Django."""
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
            rehearsal = start - timedelta(minutes=settings["rehearsal_minutes"]) if weekday == 6 and settings["rehearsal_minutes"] else None
            yield {"key": f"{day.isoformat()}:{slot}", "title": settings.get(f"{slot}_title") or title,
                   "start": start, "end": end, "rehearsal": rehearsal,
                   "communion": communion, "teams": regular_teams(day, anchor, worship, first_base, second_base, slot=slot)}
        day += timedelta(days=1)
