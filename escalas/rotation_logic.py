"""Calendar and candidate selection helpers independent of Django."""
from datetime import timedelta

from .slot_matching import match_slots


def week_start(day):
    return day - timedelta(days=day.weekday())


def base_for_day(day, anchor_monday, first_base, second_base):
    # Floor division also works for dates before the anchor, and across years.
    return (first_base, second_base)[((week_start(day) - anchor_monday).days // 7) % 2]


def regular_teams(day, anchor_monday, worship, first_base, second_base, *, slot=None):
    if day.weekday() not in (4, 5, 6):
        return ()
    base = base_for_day(day, anchor_monday, first_base, second_base)
    first_ebd = day.weekday() == 6 and day.day <= 7 and slot == "ebd"
    return (base,) if day.weekday() == 4 or first_ebd else (worship, base)


def same_day_allowed(used_teams, team_id):
    return not (set(used_teams) - {team_id})


def choose_required(options):
    """One capacity per user across both teams in the same event."""
    return match_slots(options)


def adjacent_sunday_users(day, users_by_sunday):
    """Adjacent weeks across month/year boundaries; ignore non-Sundays."""
    if day.weekday() != 6:
        return set()
    return set(users_by_sunday.get(day - timedelta(days=7), ())) | set(
        users_by_sunday.get(day + timedelta(days=7), ())
    )
