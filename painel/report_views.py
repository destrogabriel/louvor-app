"""Read-only ministry reports, using the current leader/team permission scope."""
from datetime import timedelta
from urllib.parse import urlencode

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from equipe.models import TeamMember
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment
from escalas.publication import events_for_teams, valid_assignments
from musicas.models import EventSong


TABS = (("resumo", "Visão geral"), ("integrantes", "Integrantes"),
        ("historico", "Histórico"), ("musicas", "Músicas"))
STATUS = EventAssignment.Status


class ReportFilters(forms.Form):
    inicio = forms.DateField(label="Data inicial", input_formats=["%Y-%m-%d"],
                             widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    fim = forms.DateField(label="Data final", input_formats=["%Y-%m-%d"],
                          widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    equipe = forms.ChoiceField(label="Equipe", required=False)
    ordem = forms.ChoiceField(label="Ordenar integrantes", required=False, choices=(
        ("mais", "Mais eventos escalados"), ("menos", "Menos eventos escalados"),
        ("nome", "Nome"),
    ))

    def __init__(self, *args, team_options, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.today = today
        self.fields["equipe"].choices = [("", "Todas as equipes autorizadas")] + [
            (str(team.pk), f"{team.name} · {team.church.name}") for team in team_options
        ]
        for field in ("inicio", "fim"):
            self.fields[field].widget.attrs["max"] = today.isoformat()

    def clean(self):
        data = super().clean()
        start, end = data.get("inicio"), data.get("fim")
        if start and end:
            if start > end:
                self.add_error("fim", "A data final deve ser igual ou posterior à inicial.")
            elif end > self.today:
                self.add_error("fim", "Escolha uma data até hoje.")
            elif (end - start).days > 365:
                self.add_error("fim", "Selecione um período de até 366 dias.")
        return data


def status_counts():
    return {
        "total": Count("pk"),
        "confirmed": Count("pk", filter=Q(status=STATUS.CONFIRMED)),
        "pending": Count("pk", filter=Q(status=STATUS.PENDING)),
        "declined": Count("pk", filter=Q(status=STATUS.DECLINED)),
    }


def percentage(numerator, denominator):
    return round(100 * numerator / denominator) if denominator else 0


def member_rows(assignments, teams, order):
    """One row per person, with distinct non-declined events, not functions."""
    current = TeamMember.objects.filter(
        team__in=teams, is_active=True, user__is_active=True,
    ).order_by().values("user_id", "user__first_name", "user__last_name").distinct()
    rows = {}
    for member in current:
        uid = member["user_id"]
        rows[uid] = {
            "user_id": uid,
            "name": (member["user__first_name"] + " " + member["user__last_name"]).strip() or f"Integrante #{uid}",
            "active": True, "events": 0, "total": 0, "confirmed": 0, "pending": 0, "declined": 0,
        }
    recorded = assignments.order_by().values(
        "member__user_id", "member__user__first_name", "member__user__last_name",
    ).annotate(
        events=Count("event_id", distinct=True, filter=~Q(status=STATUS.DECLINED)),
        **status_counts(),
    )
    for row in recorded:
        uid = row["member__user_id"]
        info = rows.setdefault(uid, {
            "user_id": uid,
            "name": (row["member__user__first_name"] + " " + row["member__user__last_name"]).strip() or f"Integrante #{uid}",
            "active": False,
        })
        info.update({field: row[field] for field in ("events", "total", "confirmed", "pending", "declined")})
    for row in rows.values():
        row["rate"] = percentage(row["confirmed"], row["total"])
    if order == "nome":
        key = lambda row: (row["name"].casefold(), row["user_id"])
    elif order == "menos":
        key = lambda row: (row["events"], row["name"].casefold(), row["user_id"])
    else:
        key = lambda row: (-row["events"], row["name"].casefold(), row["user_id"])
    return sorted(rows.values(), key=key)


@never_cache
@login_required
@require_safe
def ministry_reports(request):
    managed = teams_for(request.user, leaders_only=True)
    team_options = list(managed.select_related("church").order_by("church__name", "name", "pk"))
    if not request.user.is_active or (not request.user.is_superuser and not team_options):
        raise PermissionDenied
    today = timezone.localdate()
    params = request.GET.copy()
    for key, default in (("inicio", (today - timedelta(days=29)).isoformat()),
                         ("fim", today.isoformat()), ("ordem", "mais")):
        if key not in params:
            params[key] = default
    tab = params.get("aba", "resumo")
    if tab not in dict(TABS):
        tab = "resumo"
    form = ReportFilters(params, team_options=team_options, today=today)
    context = {"form": form, "tab": tab, "has_results": False}
    if not form.is_valid():
        return render(request, "painel/ministry_reports.html", context, status=400)

    cleaned = form.cleaned_data
    teams = managed.filter(pk=int(cleaned["equipe"])) if cleaned["equipe"] else managed
    start, end = cleaned["inicio"], cleaned["fim"]
    events = events_for_teams(teams).filter(
        is_published=True, status=Event.Status.SCHEDULED,
        start_at__date__gte=start, start_at__date__lte=end, end_at__lte=timezone.now(),
    )
    # Keep historical assignments from now-inactive people, but never include
    # other teams' assignments or invalid links from legacy/admin writes.
    assignments = valid_assignments(EventAssignment.objects.filter(
        event_id__in=events.order_by().values("pk"), member__team__in=teams,
    ))
    counts = assignments.aggregate(**status_counts(), people=Count("member__user_id", distinct=True))
    event_count = events.count()
    counts["rate"] = percentage(counts["confirmed"], counts["total"])
    counts["decline_rate"] = percentage(counts["declined"], counts["total"])
    counts["events"] = event_count
    base_query = urlencode({"inicio": start.isoformat(), "fim": end.isoformat(),
                            "equipe": cleaned["equipe"], "ordem": cleaned["ordem"] or "mais"})
    tabs = [{"key": key, "label": label, "query": f"{base_query}&aba={key}"} for key, label in TABS]
    context.update({
        "has_results": True, "counts": counts, "tabs": tabs,
        "period_start": start, "period_end": end,
        "pagination_query": f"{base_query}&aba={tab}",
    })
    if tab == "resumo":
        context["functions"] = assignments.order_by().values(
            "function_id", "function__name",
        ).annotate(**status_counts()).order_by("-total", "function__name", "function_id")
    elif tab == "integrantes":
        rows = member_rows(assignments, teams, cleaned["ordem"] or "mais")
        page = Paginator(rows, 20).get_page(request.GET.get("page"))
        context.update({"member_rows": page.object_list, "page_obj": page,
                        "current_without_events": sum(row["active"] and not row["events"] for row in rows)})
    elif tab == "historico":
        page = Paginator(events.select_related("team__church").order_by("-start_at", "-pk"), 15).get_page(request.GET.get("page"))
        page_events = list(page.object_list)
        stats = {row["event_id"]: row for row in assignments.filter(
            event_id__in=[event.pk for event in page_events],
        ).order_by().values("event_id").annotate(**status_counts())}
        context.update({"page_obj": page, "event_rows": [{
            "event": event, "stats": stats.get(event.pk, {"total": 0, "confirmed": 0, "pending": 0, "declined": 0}),
        } for event in page_events]})
    else:
        # Repertoire belongs to the shared event, not to any specific team.
        # Historical archived songs are counted; foreign-church links are not.
        song_usage = EventSong.objects.filter(
            event_id__in=events.order_by().values("pk"),
            song__team__church_id=F("event__team__church_id"),
        ).order_by().values("song_id", "song__title", "song__artist", "song__team__church__name").annotate(
            uses=Count("event_id", distinct=True),
        ).order_by("-uses", "song__title", "song_id")
        page = Paginator(song_usage, 20).get_page(request.GET.get("page"))
        context.update({"song_rows": page.object_list, "page_obj": page})
    return render(request, "painel/ministry_reports.html", context)
