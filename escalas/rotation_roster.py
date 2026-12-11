"""Read-only rotation planner. Only reviewed, future draft services are changed.

Required roles are matched jointly across the vocal and instrumental teams.
A person can serve the same team twice in a day, but never switch teams in
an automatically suggested assignment. Optional acoustic slots are handled
only after required roles for the day have been considered.
"""
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from itertools import groupby

from django.db.models import Count, Max
from django.utils import timezone

from equipe.models import TeamMember
from .models import Event, EventAssignment
from .publication import valid_assignments
from .rotation_logic import regular_teams, same_day_allowed, choose_required
from .smart_roster import eligible_members, HISTORY_DAYS


MAX_EVENTS = 20


def local_day(event):
    return timezone.localtime(event.start_at).date()


def desired_teams(rule, event):
    return regular_teams(local_day(event), rule.anchor_monday, rule.worship_team_id,
                         rule.first_base_id, rule.second_base_id)


def event_formation(rule, event):
    """Propose participant links, but never remove an assigned team or touch a
    special formation. A conflicting empty draft can change primary team only
    after the administrator has explicitly approved the preview.
    """
    desired = desired_teams(rule, event)
    current = {event.team_id, *event.additional_teams.values_list("pk", flat=True)}
    if event.event_type != Event.EventType.SERVICE or not desired:
        return {"error": "Evento fora das regras regulares."}
    if not current <= set(rule.team_ids):
        return {"error": "Formação personalizada: equipes especiais serão preservadas."}
    removed = current - set(desired)
    if removed and (event.assignments.exists() or event.repertoire_items.exists()):
        return {"error": "A formação existente difere do rodízio e já possui escalações ou repertório. Revise manualmente."}
    primary = event.team_id if event.team_id in desired else desired[0]
    additional = sorted(set(desired) - {primary})
    return {"team_ids": desired, "primary": primary, "additional": additional,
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
    projected = {}
    results = []
    if not events:
        return {"events": [], "additions": 0, "missing": 0, "changes": 0, "skipped": 0}
    start = timezone.make_aware(datetime.combine(local_day(events[0]), time.min))
    end = timezone.make_aware(datetime.combine(local_day(events[-1]) + timedelta(days=1), time.min))
    existing_days = valid_assignments(EventAssignment.objects.filter(
        event__team__church_id=rule.church_id, event__status=Event.Status.SCHEDULED,
        event__start_at__gte=start, event__start_at__lt=end,
    ).exclude(status=EventAssignment.Status.DECLINED)).values_list(
        "event__start_at", "member__user_id", "member__team_id")
    for stamp, user, team in existing_days:
        day_usage[timezone.localtime(stamp).date(), user].add(team)

    def record(item, row):
        item["rows"].append(row)
        event, member = item["event"], row["member"]
        day_usage[local_day(event), member.user_id].add(member.team_id)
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

    def options_for(item, *, optional):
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
        memberships = {team_id: list(eligible_members(event, teams[team_id])) for team_id in formation["team_ids"]}
        user_ids = {m.user_id for members in memberships.values() for m in members}
        history, older = history_for(event, user_ids)
        # Reserve people who belong to the active base when alternatives exist
        # for vocals, without excluding those who merely have a second membership.
        base_id = next(t for t in formation["team_ids"] if t != rule.worship_team_id)
        base_users = set(TeamMember.objects.filter(team_id=base_id, is_active=True,
            removed_at__isnull=True, user__is_active=True).values_list("user_id", flat=True))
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
                              and (m.pk, fn.pk) not in exact and available_for(event, team, m, occupied)]
                def rank(m):
                    total, last = history.get(m.user_id, (0, older))
                    return (team_id == rule.worship_team_id and m.user_id in base_users,
                            total, last, m.user.get_full_name().casefold(), m.pk)
                candidates.sort(key=rank)
                options[slot] = [m.user_id for m in candidates]
                by_slot[slot] = ({m.user_id: m for m in candidates}, fn)
        for slot, user in choose_required(options).items():
            members, fn = by_slot[slot]
            record(item, {"member": members[user], "function": fn, "optional": optional})

    for day, group in groupby(events, key=local_day):
        day_items = []
        for event in group:
            formation = event_formation(rule, event)
            item = {"event": event, "formation": formation, "rows": [], "summary": [], "missing": 0}
            if not formation.get("error"):
                item["teams"] = [teams[pk] for pk in formation["team_ids"]]
                options_for(item, optional=False)
                day_items.append(item)
            results.append(item)
        # The optional acoustic slot never consumes a candidate needed for a
        # required role in the second service on that day.
        if include_acoustic and rule.acoustic_id:
            for item in day_items:
                options_for(item, optional=True)
        for item in day_items:
            event = item["event"]
            active = event.assignments.filter(member__is_active=True, member__removed_at__isnull=True,
                member__user__is_active=True, member__team__is_active=True, function__is_active=True).exclude(
                status=EventAssignment.Status.DECLINED)
            existing = Counter(active.values_list("member__team_id", "function_id"))
            added = Counter((r["member"].team_id, r["function"].pk) for r in item["rows"])
            for team in item["teams"]:
                for fn, optional in roles_for(rule, team.pk, include_acoustic):
                    key = (team.pk, fn.pk)
                    missing = not (existing[key] or added[key])
                    item["summary"].append({"team": team, "function": fn, "optional": optional,
                        "existing": existing[key], "suggested": added[key], "missing": missing})
                    if missing and not optional:
                        item["missing"] += 1
    return {"events": results, "additions": sum(len(i["rows"]) for i in results),
            "missing": sum(i["missing"] for i in results),
            "changes": sum(bool(i["formation"].get("changed")) for i in results),
            "skipped": sum(bool(i["formation"].get("error")) for i in results)}
