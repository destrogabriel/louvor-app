"""Read-only rotation planner. Only reviewed, future draft services are changed.

Required roles are matched jointly across the vocal and instrumental teams.
Distinct people are matched across the whole day first. A repeat in the same
team is allowed only as a fallback for required roles; team switches remain
blocked. Optional acoustic slots never introduce a same-day repeat. Adjacent
Sundays prefer fresh people while preserving mandatory coverage.
"""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from itertools import groupby

from django.db.models import Count, Max
from django.utils import timezone

from equipe.models import TeamMember
from .models import Event, EventAssignment
from .publication import valid_assignments
from .leader_bases import rotation_exclusions
from .rotation_logic import regular_teams, same_day_allowed, adjacent_sunday_users
from .smart_roster import eligible_members
from .instrument_rotation import InstrumentHistory, HISTORY_DAYS
from .slot_matching import match_slots


MAX_EVENTS = 20


def local_day(event):
    return timezone.localtime(event.start_at).date()


def desired_teams(rule, event):
    day = local_day(event)
    return regular_teams(day, rule.anchor_monday, rule.worship_team_id,
                         rule.first_base_id, rule.second_base_id,
                         slot="ebd" if event.is_first_sunday_ebd else None)


def legacy_ebd(rule, event, current, desired):
    """An existing regular first EBD can retain its links while we suggest only the base."""
    return bool(event.regular_key and event.is_first_sunday_ebd
                and current == {rule.worship_team_id, *desired})


def event_formation(rule, event):
    """Propose participant links, but never remove an assigned team or touch a
    special formation. A conflicting empty draft can change primary team only
    after the administrator has explicitly approved the preview.
    """
    desired = desired_teams(rule, event)
    current = {event.team_id, *(team.pk for team in event.additional_teams.all())}
    guests = current & event.guest_team_ids
    if event.event_type != Event.EventType.SERVICE or not desired:
        return {"error": "Evento fora das regras regulares."}
    if not current <= set(rule.team_ids):
        return {"error": "Formação personalizada: equipes especiais serão preservadas."}
    # Never detach a team or erase earlier assignments on an existing service.
    linked = current if legacy_ebd(rule, event, current, desired) else set(desired)
    if guests and current != linked:
        return {"error": "Há equipe convidada neste culto. Confira a formação manualmente."}
    removed = current - linked
    if removed and (event.assignments.exists() or event.repertoire_items.exists()):
        return {"error": "A formação existente difere do rodízio e já possui escalações ou repertório. Revise manualmente."}
    primary = event.team_id if event.team_id in linked else desired[0]
    additional = sorted(linked - {primary})
    return {"team_ids": tuple(pk for pk in desired if pk not in guests),
            "guests": sorted(guests), "primary": primary, "additional": additional,
            "before_primary": event.team_id, "before_additional": sorted(current - {event.team_id}),
            "changed": primary != event.team_id or set(additional) != current - {event.team_id}}


def roles_for(rule, team_id, include_acoustic):
    fields = ("soprano", "contralto", "tenor", "minister") if team_id == rule.worship_team_id else (
        "guitar", "drums", "keys", "bass")
    result = [(getattr(rule, name), False) for name in fields]
    if team_id != rule.worship_team_id and include_acoustic and rule.acoustic_id:
        result.append((rule.acoustic, True))
    return result


def plan_rotation(rule, events, *, include_acoustic=True):
    events = sorted(events, key=lambda e: (e.start_at, e.pk))
    teams = {team.pk: team for team in (rule.worship_team, rule.first_base, rule.second_base)}
    day_usage = defaultdict(set)
    day_events = defaultdict(set)
    sunday_users = defaultdict(set)
    projected = {}
    results = []
    if not events:
        return {"events": [], "additions": 0, "missing": 0, "changes": 0, "skipped": 0}
    excluded = rotation_exclusions(rule)
    instruments = InstrumentHistory(rule.church_id, events)
    start = timezone.make_aware(datetime.combine(local_day(events[0]) - timedelta(days=7), time.min))
    end = timezone.make_aware(datetime.combine(local_day(events[-1]) + timedelta(days=8), time.min))
    existing_days = valid_assignments(EventAssignment.objects.filter(
        event__team__church_id=rule.church_id, event__status=Event.Status.SCHEDULED,
        event__start_at__gte=start, event__start_at__lt=end,
    ).exclude(status=EventAssignment.Status.DECLINED)).values_list(
        "event__start_at", "member__user_id", "member__team_id", "event_id")
    for stamp, user, team, event_id in existing_days:
        day = timezone.localtime(stamp).date()
        day_usage[day, user].add(team)
        day_events[day, user].add(event_id)
        if day.weekday() == 6:
            sunday_users[day].add(user)

    def record(item, row):
        item["rows"].append(row)
        event, member = item["event"], row["member"]
        instruments.record(event, row)
        day_usage[local_day(event), member.user_id].add(member.team_id)
        day_events[local_day(event), member.user_id].add(event.pk)
        if local_day(event).weekday() == 6:
            sunday_users[local_day(event)].add(member.user_id)
        projected.setdefault(event.pk, (event, set()))[1].add(member.user_id)

    def available_for(event, team, member, occupied):
        if member.user_id in occupied or not same_day_allowed(day_usage[local_day(event), member.user_id], team.pk):
            return False
        return not any(member.user_id in users and prior.pk != event.pk
                       and prior.arrival_at < event.end_at and prior.end_at > event.arrival_at
                       for prior, users in projected.values())

    def history_for(event, candidates):
        older = event.start_at - timedelta(days=HISTORY_DAYS)
        qs = valid_assignments(EventAssignment.objects.filter(
            event__team__church_id=rule.church_id, event__status=Event.Status.SCHEDULED,
            event__start_at__gte=older, event__start_at__lt=event.start_at,
            member__user_id__in=candidates,
        ).exclude(status=EventAssignment.Status.DECLINED))
        history = {row["member__user_id"]: (row["total"], row["last"]) for row in qs.order_by().values(
            "member__user_id").annotate(total=Count("event_id", distinct=True), last=Max("event__start_at"))}
        persisted = set(qs.filter(event_id__in=projected).values_list("event_id", "member__user_id"))
        for prior, users in projected.values():
            if not older <= prior.start_at < event.start_at:
                continue
            for user in users & candidates:
                if (prior.pk, user) not in persisted:
                    total, last = history.get(user, (0, older))
                    history[user] = (total + 1, max(last, prior.start_at))
        return history, older

    def options_for(item, *, optional, fresh_only=False):
        event = item["event"]
        formation = item["formation"]
        existing = list(event.assignments.select_related("member__user", "member__team", "function"))
        active = [a for a in existing if a.status != EventAssignment.Status.DECLINED]
        occupied = {a.member.user_id for a in active} | {r["member"].user_id for r in item["rows"]}
        exact = {(a.member_id, a.function_id) for a in existing}
        counts = Counter((a.member.team_id, a.function_id) for a in active if
                         a.member.is_active and a.member.removed_at is None and a.member.user.is_active and
                         a.member.team.is_active and a.function.is_active)
        counts.update((r["member"].team_id, r["function"].pk) for r in item["rows"])
        memberships = {
            team_id: list(eligible_members(event, teams[team_id], excluded=excluded.get(team_id, ())))
            for team_id in formation["team_ids"]
        }
        user_ids = {m.user_id for members in memberships.values() for m in members}
        history, older = history_for(event, user_ids)
        adjacent = adjacent_sunday_users(local_day(event), sunday_users)
        # Reserve people who belong to the active base when alternatives exist
        # for vocals, without excluding those who merely have a second membership.
        base_id = next((t for t in formation["team_ids"] if t != rule.worship_team_id), None)
        base_users = set()
        if base_id is not None:
            base_users = set(TeamMember.objects.filter(team_id=base_id, is_active=True,
                removed_at__isnull=True, user__is_active=True).exclude(
                    user_id__in=excluded[base_id]).values_list("user_id", flat=True))
        options, by_slot = {}, {}
        # In a tie for the same versatile musician, prioritize the base.
        for team_id in sorted(formation["team_ids"], key=lambda pk: pk == rule.worship_team_id):
            team = teams[team_id]
            for fn, is_optional in roles_for(rule, team_id, include_acoustic):
                if is_optional != optional:
                    continue
                slot = (team_id, fn.pk)
                if counts[slot]:
                    continue
                candidates = [m for m in memberships[team_id] if fn.pk in {f.pk for f in m.smart_functions}
                              and (m.pk, fn.pk) not in exact and available_for(event, team, m, occupied)
                              and (not fresh_only or not day_events[local_day(event), m.user_id])]
                def rank(m):
                    total, last = history.get(m.user_id, (0, older))
                    return (m.user_id in adjacent,
                            team_id == rule.worship_team_id and m.user_id in base_users,
                            total, last, m.user.get_full_name().casefold(), m.pk)
                candidates.sort(key=rank)
                options[slot] = [m.user_id for m in candidates]
                by_slot[slot] = ({m.user_id: m for m in candidates}, fn)
        priorities = instruments.priorities(
            event, options, {slot: fn for slot, (_, fn) in by_slot.items()}, user_id=lambda candidate: candidate
        )
        return options, by_slot, priorities

    def fresh_day(items, *, optional):
        # One capacity per person for all selected services on this date, not
        # just for each individual event. Scarce roles in the evening can
        # reserve a musician even when the morning service has more choices.
        options, details, priorities = {}, {}, {}
        for item in items:
            slots, lookup, weights = options_for(item, optional=optional, fresh_only=True)
            for slot, candidates in slots.items():
                key = (item["event"].pk, *slot)
                options[key] = candidates
                priorities[key] = weights.get(slot, 0)
                details[key] = (item, *lookup[slot])
        # First maximize fresh Sunday capacities, then augment with previous
        # or next Sunday participants if that fills more mandatory slots.
        if not items:
            return
        adjacent = adjacent_sunday_users(local_day(items[0]["event"]), sunday_users)
        preferred = {user for candidates in options.values() for user in candidates if user not in adjacent}
        matched = match_slots(options, preferred=preferred if adjacent else None, priorities=priorities)
        for key, user in matched.items():
            item, members, fn = details[key]
            record(item, {"member": members[user], "function": fn, "optional": optional})

    def fill_required(item):
        options, by_slot, priorities = options_for(item, optional=False)
        day = local_day(item["event"])
        preferred = {user for candidates in options.values() for user in candidates
                     if not day_events[day, user]}
        for slot, user in match_slots(options, preferred=preferred, priorities=priorities).items():
            members, fn = by_slot[slot]
            record(item, {"member": members[user], "function": fn, "optional": False})

    for day, group in groupby(events, key=local_day):
        day_items = []
        for event in group:
            formation = event_formation(rule, event)
            item = {"event": event, "formation": formation, "rows": [], "summary": [], "missing": 0}
            if not formation.get("error"):
                item["teams"] = [teams[pk] for pk in formation["team_ids"]]
                if item["teams"]:
                    day_items.append(item)
            results.append(item)
        fresh_day(day_items, optional=False)
        # Only repeat if a mandatory slot remains unfilled. Recheck eligibility,
        # including all suggestions already made for this day.
        for item in day_items:
            fill_required(item)
        # Optional acoustic roles must not displace a mandatory role or require
        # somebody to play a second service on the same date.
        if include_acoustic and rule.acoustic_id:
            fresh_day(day_items, optional=True)
        for item in day_items:
            event = item["event"]
            active = event.assignments.filter(member__is_active=True, member__removed_at__isnull=True,
                member__user__is_active=True, member__team__is_active=True, function__is_active=True).exclude(
                status=EventAssignment.Status.DECLINED)
            existing = Counter(active.values_list("member__team_id", "function_id"))
            for row in item["rows"]:
                row["repeat_day"] = len(day_events[day, row["member"].user_id]) > 1
            added = Counter((r["member"].team_id, r["function"].pk) for r in item["rows"])
            for team in item["teams"]:
                for fn, optional in roles_for(rule, team.pk, include_acoustic):
                    key = (team.pk, fn.pk)
                    missing = not (existing[key] or added[key])
                    item["summary"].append({"team": team, "function": fn, "optional": optional,
                        "existing": existing[key], "suggested": added[key], "missing": missing})
                    if missing and not optional:
                        item["missing"] += 1
    # Recompute after all dates: a later fallback can make an earlier
    # suggestion consecutive too. Include the warning in the signed preview.
    for item in results:
        adjacent = adjacent_sunday_users(local_day(item["event"]), sunday_users)
        for row in item["rows"]:
            row["repeat_sunday"] = row["member"].user_id in adjacent
    return {"events": results, "additions": sum(len(i["rows"]) for i in results),
            "missing": sum(i["missing"] for i in results),
            "changes": sum(bool(i["formation"].get("changed")) for i in results),
            "skipped": sum(bool(i["formation"].get("error")) for i in results)}
