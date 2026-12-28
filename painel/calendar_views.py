import calendar
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.http import require_safe

from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment, WeeklyRotation
from escalas.leader_bases import rotation_exclusions
from escalas.publication import agenda_events_for, church_calendar_events_for, valid_assignments


MONTH_NAMES = (
    "", "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)
MIN_YEAR = 1900
MAX_YEAR = 2100


def parse_month(value, today):
    try:
        if len(value) == 7 and value[4] == "-":
            month = date.fromisoformat(value + "-01")
            if MIN_YEAR <= month.year <= MAX_YEAR:
                return month
    except ValueError:
        pass
    return today.replace(day=1)


def next_month(month):
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def event_kind(event):
    if event.status == Event.Status.CANCELLED:
        return "cancelled"
    if event.is_communion:
        return "communion"
    return {
        "SERVICE": "service",
        "REHEARSAL": "rehearsal",
        "SPECIAL": "special",
    }.get(str(event.event_type).upper(), "other")


def date_span(start_at, end_at, month, following, tz):
    """Dias locais ocupados pelo evento, limitados ao mês exibido.

    O instante de término é exclusivo: terminar à meia-noite não
    ocupa o dia seguinte.
    """
    if end_at <= start_at:
        return
    first = max(month, start_at.astimezone(tz).date())
    last = min(
        following - timedelta(days=1),
        (end_at - timedelta(microseconds=1)).astimezone(tz).date(),
    )
    for offset in range((last - first).days + 1):
        yield first + timedelta(days=offset)


def default_scale_team(user, managed_teams):
    """Never mistake global management access for the user's own team."""
    if len(managed_teams) == 1:
        return str(managed_teams[0].pk)
    own_ids = set(user.team_memberships.filter(
        team_id__in=[t.pk for t in managed_teams], is_active=True, removed_at__isnull=True,
    ).values_list("team_id", flat=True))
    if len(own_ids) > 1:
        for rule in WeeklyRotation.objects.filter(first_base_id__in=own_ids, second_base_id__in=own_ids):
            for team_id, blocked in rotation_exclusions(rule, user_id=user.pk).items():
                if user.pk in blocked:
                    own_ids.discard(team_id)
    return str(next(iter(own_ids))) if len(own_ids) == 1 else ""


@login_required
@require_safe
def calendar_view(request):
    today = timezone.localdate()
    month = parse_month(request.GET.get("mes", ""), today)
    following = next_month(month)
    month_key = month.strftime("%Y-%m")

    default_day = today if today.replace(day=1) == month else month
    try:
        selected = date.fromisoformat(request.GET.get("dia", ""))
    except ValueError:
        selected = default_day
    if not month <= selected < following:
        selected = default_day

    tz = timezone.get_current_timezone()
    month_start = timezone.make_aware(datetime.combine(month, time.min), tz)
    month_end = timezone.make_aware(datetime.combine(following, time.min), tz)

    managed_teams = teams_for(request.user, leaders_only=True).select_related("church").order_by(
        "church__name", "name", "pk"
    )
    can_create = bool(managed_teams)
    mode = request.GET.get("modo", "") if can_create else ""
    if mode not in ("gerenciar", "rascunhos", "escalas"):
        mode = ""
    management = bool(mode)
    published = church_calendar_events_for(request.user)
    managed = agenda_events_for(request.user, management=True) if can_create else Event.objects.none()
    team_key = ""
    invalid_team = False
    if mode == "escalas":
        team_key = request.GET.get("equipe") or default_scale_team(request.user, managed_teams)
        team_ids = [team.pk for team in managed_teams if str(team.pk) == team_key]
        invalid_team = bool(team_key) and not team_ids
        assignments = valid_assignments(EventAssignment.objects.filter(
            member__team_id__in=team_ids, member__is_active=True,
            member__removed_at__isnull=True, member__user__is_active=True,
        ).exclude(status=EventAssignment.Status.DECLINED))
        scoped_events = managed.filter(pk__in=assignments.order_by().values("event_id"))
    elif mode == "gerenciar":
        # Existing return links from the editor must still find empty services.
        scoped_events = managed
    elif mode == "rascunhos":
        scoped_events = managed.filter(is_published=False)
    else:
        scoped_events = Event.objects.filter(
            Q(pk__in=published.order_by().values("pk")) |
            Q(pk__in=managed.filter(is_published=False).order_by().values("pk"))
        )
    events = scoped_events.filter(
        start_at__lt=month_end,
        end_at__gt=month_start,
    ).select_related("team").prefetch_related("additional_teams").order_by("start_at", "pk")

    by_day = defaultdict(list)
    for event in events:
        event.calendar_kind = event_kind(event)
        for day in date_span(event.start_at, event.end_at, month, following, tz):
            by_day[day].append(event)

    weeks = []
    for week in calendar.Calendar(firstweekday=calendar.SUNDAY).monthdatescalendar(
        month.year, month.month
    ):
        cells = []
        for day in week:
            if day.month != month.month:
                cells.append(None)
                continue
            items = by_day.get(day, [])
            cells.append({
                "date": day,
                "key": day.isoformat(),
                "number": day.day,
                "today": day == today,
                "selected": day == selected,
                "count": len(items),
                "kinds": list(dict.fromkeys(item.calendar_kind for item in items)),
            })
        weeks.append(cells)

    previous = (month - timedelta(days=1)).replace(day=1)
    filters = f"modo={mode}" if mode else ""
    if team_key and not invalid_team:
        filters += f"&equipe={team_key}"
    return render(request, "painel/calendar.html", {
        "weeks": weeks,
        "month_label": f"{MONTH_NAMES[month.month]} de {month.year}",
        "month_key": month_key,
        "previous_month": previous.strftime("%Y-%m") if previous.year >= MIN_YEAR else "",
        "next_month": following.strftime("%Y-%m") if following.year <= MAX_YEAR else "",
        "selected_day": selected,
        "selected_events": by_day.get(selected, []),
        "can_create": can_create,
        "management": management,
        "calendar_filter": mode,
        "calendar_query": filters,
        "calendar_teams": managed_teams,
        "calendar_team": team_key,
        "calendar_team_invalid": invalid_team,
        "show_church": len({team.church_id for team in managed_teams}) > 1,
    })
