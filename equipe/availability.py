"""Half-open event times mapped to inclusive local dates, with no day expansion."""
from datetime import time, timedelta

from django.db.models import OuterRef, Q
from django.utils import timezone

from .models import Unavailability


Shift = Unavailability.Shift


def shift_dates(start_at, end_at, shift):
    """First and last dates touched in this shift. Ending at 00:00 is exclusive."""
    if end_at <= start_at:
        return None
    start = timezone.localtime(start_at)
    last = timezone.localtime(end_at - timedelta(microseconds=1))
    first_day, last_day = start.date(), last.date()
    if shift == Shift.MORNING and start.time() >= time(12):
        first_day += timedelta(days=1)
    if shift == Shift.NIGHT and last.time() < time(18):
        last_day -= timedelta(days=1)
    return (first_day, last_day) if first_day <= last_day else None


def unavailable_for(event):
    """The same time test for manual picks, automatic rosters and substitutions."""
    windows = Q(pk__in=[])
    for shift in Shift.values:
        span = shift_dates(event.arrival_at, event.end_at, shift)
        if span:
            first, last = span
            windows |= Q(shift=shift, start_date__lte=last, end_date__gte=first)
    return Unavailability.objects.filter(windows)


def automatic_conflicts(event):
    # Earlier versions used all active links for automatic suggestions.
    # New entries are per team, including a separate row for each selected team.
    return unavailable_for(event).filter(
        Q(member_id=OuterRef("pk")) | Q(team_only=False),
        member__user_id=OuterRef("user_id"), member__is_active=True,
        member__removed_at__isnull=True, member__team__is_active=True,
        member__team__church__is_active=True,
    )
