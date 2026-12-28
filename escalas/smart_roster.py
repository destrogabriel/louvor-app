"""Draft-only roster suggestions; no write or notification in the planner."""
from collections import Counter
from datetime import datetime, time, timedelta

from django.db.models import Count, Exists, Max, OuterRef, Prefetch, Q
from django.utils import timezone

from equipe.availability import automatic_conflicts
from equipe.models import MinistryFunction, TeamMember
from .models import Event, EventAssignment
from .publication import valid_assignments
from .leader_bases import excluded_leaders
from .team_roles import team_functions
from .slot_matching import match_slots
from .instrument_rotation import InstrumentHistory, HISTORY_DAYS

MAX_PER_FUNCTION = 20
MAX_TOTAL = 100

# A vocal line is an authorized function, not a guess based on name, gender,
# or an informational profile. The catalog already has these precise roles.
STANDARD_VOICE = (
    ("Tenor", MinistryFunction.Category.VOCAL, ("tenor",)),
    ("Soprano", MinistryFunction.Category.VOCAL, ("soprano",)),
    ("Contralto", MinistryFunction.Category.VOCAL, ("contralto",)),
    ("Ministro de louvor", MinistryFunction.Category.MINISTRY, ("ministro de louvor", "ministro")),
)


def standard_formation(functions):
    """Default one of each vocal role for vocal teams, one minister for a
    ministry-only team. Prefer a catalog role already linked to the team.
    Return missing catalog roles explicitly rather than guessing a voice.
    """
    functions = list(functions)
    has_voice = any(fn.category == MinistryFunction.Category.VOCAL for fn in functions)
    roles = STANDARD_VOICE if has_voice else STANDARD_VOICE[-1:]
    chosen = []
    missing = []
    for label, category, aliases in roles:
        matches = [fn for fn in functions if fn.category == category and fn.name.strip().casefold() in aliases]
        if not matches and has_voice:
            matches = [fn for fn in MinistryFunction.objects.filter(is_active=True, category=category).order_by("pk")
                       if fn.name.strip().casefold() in aliases]
        if matches:
            chosen.append(min(matches, key=lambda fn: (aliases.index(fn.name.strip().casefold()), fn.pk)))
        elif has_voice:
            missing.append(label)
    return chosen, missing


def roster_functions(event, team):
    return roster_functions_for_events([event], team)


def roster_functions_for_events(events, team):
    # Include configured functions even if their members are currently inactive,
    # plus existing assignments. This lets the planner report unfilled roles.
    configured = TeamMember.functions.through.objects.filter(
        teammember__team=team, teammember__removed_at__isnull=True,
    ).values("ministryfunction_id")
    assigned = EventAssignment.objects.filter(event__in=events, member__team=team).order_by().values("function_id")
    return team_functions(team).filter(
        Q(pk__in=configured) | Q(pk__in=assigned)
    ).order_by("name", "pk")


def active_counts(event, team):
    return Counter(dict(event.assignments.filter(
        member__team=team, member__is_active=True, member__removed_at__isnull=True,
        member__user__is_active=True, function__is_active=True,
    ).exclude(status=EventAssignment.Status.DECLINED).order_by().values("function_id")
        .annotate(total=Count("pk")).values_list("function_id", "total")))


def eligible_members(event, team, *, excluded=None):
    if team.pk in event.guest_team_ids:
        return TeamMember.objects.none()
    if event.is_first_sunday_ebd:
        rotation = getattr(team.church, "weekly_rotation", None)
        if rotation and team.pk == rotation.worship_team_id:
            return TeamMember.objects.none()
    if excluded is None:
        excluded = excluded_leaders(team)
    unavailable = automatic_conflicts(event)
    conflicts = EventAssignment.overlapping(event).filter(member__user_id=OuterRef("user_id"))
    candidates = TeamMember.objects.filter(
        team=team, is_active=True, removed_at__isnull=True, user__is_active=True,
        team__is_active=True, team__church__is_active=True,
    ).exclude(user_id__in=excluded).filter(~Exists(unavailable), ~Exists(conflicts))
    if event.is_published:
        # A member who cannot attend must not come back under another instrument or team.
        declined = EventAssignment.objects.filter(
            event=event, member__user_id=OuterRef("user_id"), status=EventAssignment.Status.DECLINED,
        )
        candidates = candidates.filter(~Exists(declined))
    return candidates.select_related("user", "team__church").prefetch_related(
        Prefetch("functions", queryset=MinistryFunction.objects.filter(is_active=True), to_attr="smart_functions")
    ).order_by("pk")


def plan_roster(event, team, functions, quotas, *, projected=(), excluded=None, instruments=None):
    """Return reviewed additions and gaps. All IDs come from scoped queries.

    Quotas are desired totals, not additive requests; no existing row is removed.
    Count distinct events in the same church in the 90 days before the target
    (including future drafts before that date, excluding cancelled/declined).
    Projected earlier batch events are treated as commitments without writes.
    """
    if team.pk in event.guest_team_ids:
        return {"rows": [], "summary": [], "missing": 0}
    functions = {function.pk: function for function in functions if function.pk in quotas}
    counts = active_counts(event, team)
    # Earlier batch suggestions are not in the database yet. Treat them as
    # occupied time slots so two overlapping events cannot suggest one person.
    blocked = {user_id for prior, users in projected
               if prior.arrival_at < event.end_at and prior.end_at > event.arrival_at
               for user_id in users}
    members = [member for member in eligible_members(event, team, excluded=excluded) if member.user_id not in blocked]
    by_user = {member.user_id: member for member in members}
    history = {row["member__user_id"]: (row["total"], row["last"]) for row in
        valid_assignments(EventAssignment.objects.filter(
            member__user_id__in=by_user, event__team__church_id=team.church_id,
            event__status=Event.Status.SCHEDULED,
            event__start_at__gte=event.start_at - timedelta(days=HISTORY_DAYS),
            event__start_at__lt=event.start_at,
        ).exclude(status=EventAssignment.Status.DECLINED)).order_by().values("member__user_id")
        .annotate(total=Count("event_id", distinct=True), last=Max("event__start_at"))}
    # Count a proposed participation once per event (even with several roles),
    # and never double-count an event already present in the persisted history.
    prior_events = [(prior, users) for prior, users in projected
                    if event.start_at - timedelta(days=HISTORY_DAYS) <= prior.start_at < event.start_at]
    if prior_events:
        persisted = set(valid_assignments(EventAssignment.objects.filter(
            event_id__in=[prior.pk for prior, _ in prior_events],
            member__user_id__in=by_user,
        ).exclude(status=EventAssignment.Status.DECLINED)).values_list("event_id", "member__user_id"))
        for prior, users in prior_events:
            for user_id in users & by_user.keys():
                if (prior.pk, user_id) not in persisted:
                    total, last = history.get(user_id, (0, prior.start_at))
                    history[user_id] = (total + 1, max(last, prior.start_at))
    # All event memberships of the same person matter, not only this team.
    existing = list(event.assignments.values_list("member__user_id", "function_id", "function__category", "status"))
    exact = {(user, function) for user, function, _, _ in existing}
    occupied = {(user, EventAssignment.exclusive_function_group(category))
                for user, _, category, status in existing if status != EventAssignment.Status.DECLINED}
    already_assigned = {user for user, _, _, status in existing if status != EventAssignment.Status.DECLINED}
    older = event.start_at - timedelta(days=HISTORY_DAYS + 1)

    def rank(member):
        total, last = history.get(member.user_id, (0, older))
        return (total, member.user_id in already_assigned, last,
                member.user.get_full_name().casefold(), member.pk)

    members.sort(key=rank)
    capable = {m.user_id: {f.pk for f in m.smart_functions} for m in members}
    options = {}
    for function_id, function in functions.items():
        group = EventAssignment.exclusive_function_group(function.category)
        # Non-exclusive categories can fill different functions, never the
        # same function twice. Exclusive groups share a single user capacity.
        capacity = ("group", group) if group else ("function", function_id)
        candidates = [(m.user_id, capacity) for m in members
                      if function_id in capable[m.user_id]
                      and (m.user_id, function_id) not in exact
                      and (not group or (m.user_id, group) not in occupied)]
        for index in range(max(0, quotas[function_id] - counts[function_id])):
            options[(function_id, index)] = candidates
    # Prefer people not serving in another event on this date, even when
    # their 90-day workload is lower. Required vacancies still take priority.
    day = timezone.localtime(event.start_at).date()
    day_start = timezone.make_aware(datetime.combine(day, time.min))
    day_end = timezone.make_aware(datetime.combine(day + timedelta(days=1), time.min))
    day_users = set(valid_assignments(EventAssignment.objects.filter(
        event__team__church_id=team.church_id, event__status=Event.Status.SCHEDULED,
        event__start_at__gte=day_start, event__start_at__lt=day_end,
        member__user_id__in=by_user,
    ).exclude(event=event).exclude(status=EventAssignment.Status.DECLINED)).values_list("member__user_id", flat=True))
    for prior, users in projected:
        if prior.pk != event.pk and timezone.localtime(prior.start_at).date() == day:
            day_users.update(users)
    preferred = {candidate for candidates in options.values() for candidate in candidates
                 if candidate[0] not in day_users}
    priorities = {}
    if sum(fn.category == MinistryFunction.Category.INSTRUMENT for fn in functions.values()) > 1:
        instruments = instruments or InstrumentHistory(team.church_id, [event])
        priorities = instruments.priorities(
            event, options, {slot: functions[slot[0]] for slot in options}, user_id=lambda candidate: candidate[0]
        )
    matched = match_slots(options, preferred=preferred, priorities=priorities)
    rows = [{"member": by_user[matched[slot][0]], "function": functions[slot[0]]}
            for slot in options if slot in matched]
    additions = Counter(row["function"].pk for row in rows)
    summary = [{"function": fn, "desired": quotas[pk], "existing": counts[pk],
                "suggested": additions[pk], "missing": max(0, quotas[pk] - counts[pk] - additions[pk])}
               for pk, fn in functions.items()]
    return {"rows": rows, "summary": summary, "missing": sum(row["missing"] for row in summary)}
