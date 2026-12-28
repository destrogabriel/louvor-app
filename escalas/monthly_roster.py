"""Chronological, read-only planning of several events for one team."""
from .smart_roster import plan_roster
from .leader_bases import excluded_leaders
from .instrument_rotation import InstrumentHistory

MAX_EVENTS = 20
MAX_BATCH_SLOTS = 500


def plan_month(events, team, functions, quotas):
    events = sorted(events, key=lambda event: (event.start_at, event.pk))
    instruments = InstrumentHistory(team.church_id, events)
    excluded = excluded_leaders(team)
    projected = []
    results = []
    for event in events:
        plan = plan_roster(event, team, functions, quotas, projected=projected,
                           excluded=excluded, instruments=instruments)
        for row in plan["rows"]:
            instruments.record(event, row)
        results.append({"event": event, "plan": plan})
        projected.append((event, {row["member"].user_id for row in plan["rows"]}))
    return {
        "events": results,
        "additions": sum(len(item["plan"]["rows"]) for item in results),
        "missing": sum(item["plan"]["missing"] for item in results),
    }
