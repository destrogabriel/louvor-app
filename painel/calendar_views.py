import calendar
from collections import defaultdict
from datetime import date, datetime, time, timedelta

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, When
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from equipe.permissions import teams_for
from escalas.models import Event
from escalas.regular_program import service_slot
from escalas.publication import agenda_events_for, church_calendar_events_for

from .list_pagination import pagination_context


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


CALENDAR_LABELS = {
    "service": "Culto", "youth": "Jovens", "communion": "Santa Ceia",
    "special": "Especial", "rehearsal": "Ensaio", "other": "Outros",
}


def event_kind(event):
    if event.status == Event.Status.CANCELLED:
        return "cancelled"
    if event.is_communion:
        return "communion"
    if event.event_type == Event.EventType.REHEARSAL:
        return "rehearsal"
    if event.event_type in (Event.EventType.SERVICE, Event.EventType.SPECIAL):
        slot = service_slot(event.regular_key, event.title, timezone.localtime(event.start_at))
        if slot == "youth":
            return "youth"
        if event.event_type == Event.EventType.SPECIAL or slot not in ("friday", "ebd", "evening"):
            return "special"
        return "service"
    return "other"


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


def managed_drafts(user):
    return agenda_events_for(user, management=True).filter(is_published=False)


def draft_list(request, selected):
    # Keep old drafts accessible, but show the next services first.
    now = timezone.now()
    drafts = managed_drafts(request.user).order_by(
        Case(When(end_at__gt=now, then="start_at")).asc(nulls_last=True),
        "-start_at", "pk",
    ).select_related("team__church").prefetch_related("additional_teams", "guest_teams")
    page = Paginator(drafts, 20).get_page(request.GET.get("page"))
    return render(request, "painel/agenda_drafts.html", {
        "selected_day": selected,
        "now": now,
        **pagination_context(request, page),
    })


@login_required
@never_cache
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

    fragment = request.headers.get("X-Louvor-Calendar")
    can_create = fragment not in {"day", "month"} and teams_for(request.user, leaders_only=True).exists()
    if fragment == "day":
        month_start = timezone.make_aware(datetime.combine(selected, time.min), tz)
        month_end = month_start + timedelta(days=1)
    if can_create and request.GET.get("modo") == "rascunhos":
        return draft_list(request, selected)

    # Old team-filter links also open the published church calendar.
    events = church_calendar_events_for(request.user).filter(
        start_at__lt=month_end,
        end_at__gt=month_start,
    ).select_related("team").prefetch_related("additional_teams", "guest_teams").order_by("start_at", "pk")

    by_day = defaultdict(list)
    for event in events:
        event.calendar_kind = event_kind(event)
        if event.calendar_kind == "youth":
            event.calendar_label = "Culto de jovens"
        elif event.calendar_kind == "special" and event.event_type == Event.EventType.SERVICE:
            event.calendar_label = "Culto especial"
        for day in date_span(event.start_at, event.end_at, month, following, tz):
            by_day[day].append(event)

    if fragment == "day":
        # Same permissions and presentation, without shell queries or private page state.
        return HttpResponse(render_to_string("painel/calendar_day.html", {
            "selected_day": selected, "selected_events": by_day.get(selected, []),
        }))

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
            kinds = list(dict.fromkeys(item.calendar_kind for item in items))
            cells.append({
                "date": day,
                "key": day.isoformat(),
                "number": day.day,
                "today": day == today,
                "selected": day == selected,
                "count": len(items),
                "kinds": kinds,
                "description": ", ".join(CALENDAR_LABELS[kind] for kind in kinds),
            })
        weeks.append(cells)

    previous = (month - timedelta(days=1)).replace(day=1)
    context = {
        "weeks": weeks,
        "legend": CALENDAR_LABELS.items(),
        "month_label": f"{MONTH_NAMES[month.month]} de {month.year}",
        "month_key": month_key,
        "previous_month": previous.strftime("%Y-%m") if previous.year >= MIN_YEAR else "",
        "next_month": following.strftime("%Y-%m") if following.year <= MAX_YEAR else "",
        "selected_day": selected,
        "selected_events": by_day.get(selected, []),
    }
    if fragment == "month":
        return HttpResponse(render_to_string("painel/calendar_month.html", context))
    context["can_create"] = can_create
    context["draft_count"] = managed_drafts(request.user).count() if can_create else 0
    return render(request, "painel/calendar.html", context)
