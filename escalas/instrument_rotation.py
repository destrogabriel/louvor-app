"""Deterministic tie-breaking between instrument slots, before matching."""
from collections import defaultdict
from datetime import timedelta

from equipe.models import MinistryFunction
from .models import Event, EventAssignment
from .publication import valid_assignments

HISTORY_DAYS = 90


class InstrumentHistory:
    def __init__(self, church_id, events):
        self.plays = defaultdict(list)
        if not events:
            return
        first = min(event.start_at for event in events)
        last = max(event.start_at for event in events)
        past = valid_assignments(EventAssignment.objects.filter(
            event__team__church_id=church_id, event__status=Event.Status.SCHEDULED,
            event__start_at__gte=first - timedelta(days=HISTORY_DAYS),
            event__start_at__lt=last, function__category=MinistryFunction.Category.INSTRUMENT,
        ).exclude(status=EventAssignment.Status.DECLINED))
        for user, fn, when in past.order_by().values_list("member__user_id", "function_id", "event__start_at"):
            self.plays[user, fn].append(when)

    def record(self, event, row):
        if row["function"].category == MinistryFunction.Category.INSTRUMENT:
            self.plays[row["member"].user_id, row["function"].pk].append(event.start_at)

    def priorities(self, event, options, functions, *, user_id):
        """Favor underused instruments for the highest ranked versatile player.

        Never change the candidate order within a slot. All assignments still
        go through the maximum matching and same-day/Sunday preferences.
        """
        slots = [s for s in options if functions[s].category == MinistryFunction.Category.INSTRUMENT]
        if len({functions[s].pk for s in slots}) < 2:
            return {}
        roles = defaultdict(set)
        for slot in slots:
            for candidate in options[slot]:
                roles[user_id(candidate)].add(functions[slot].pk)
        start = event.start_at - timedelta(days=HISTORY_DAYS)
        priority = {}
        for user, ids in roles.items():
            if len(ids) < 2:
                continue
            usage = {}
            for fn in ids:
                plays = [t for t in self.plays.get((user, fn), ()) if start <= t < event.start_at]
                usage[fn] = (len(plays), max(plays, default=start))
            most, latest = max(usage.values())
            for fn, (count, last) in usage.items():
                # Prefer a lower count, then avoid repeating the last instrument.
                priority[user, fn] = 2 * (count - most) - int(last < latest)

        result = {}
        for slot in slots:
            for candidate in options[slot]:
                key = user_id(candidate), functions[slot].pk
                if key in priority:
                    result[slot] = priority[key]
                    break
        return result
