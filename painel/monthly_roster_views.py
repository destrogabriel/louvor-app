"""Review a signed month preview and atomically apply only the approved rows."""
from collections import Counter
from datetime import date, datetime, time

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from equipe.models import TeamMember
from equipe.permissions import teams_for
from escalas.substitutions import cover_declines
from escalas.models import Event, EventAssignment
from escalas.monthly_roster import MAX_BATCH_SLOTS, MAX_EVENTS, plan_month
from escalas.publication import events_for_teams
from escalas.smart_roster import roster_functions_for_events, standard_formation
from .month_navigation import managed_calendar_url
from .smart_roster_views import MAX_AGE, RosterRequestForm, snapshot

SALT = "louvor.monthly-roster.v1"


class MonthScopeForm(forms.Form):
    team = forms.ModelChoiceField(label="Equipe", queryset=None)
    month = forms.DateField(label="Mês", input_formats=["%Y-%m"],
                            widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}))

    def __init__(self, *args, teams, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["team"].queryset = teams

    def clean_month(self):
        month = self.cleaned_data["month"].replace(day=1)
        if month < timezone.localdate().replace(day=1) or month.year >= 9999:
            raise forms.ValidationError("Selecione o mês atual ou um mês futuro válido.")
        return month


class EventChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, event):
        return f"{timezone.localtime(event.start_at):%d/%m %H:%M} · {event.title} · {event.get_event_type_display()}"


class MonthlyRosterForm(RosterRequestForm):
    def __init__(self, *args, events, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["events"] = EventChoiceField(label="Eventos disponíveis", queryset=events,
                                                widget=forms.CheckboxSelectMultiple)
        for field in self.fields.values():
            if isinstance(field, forms.IntegerField):
                field.help_text = "Total desejado por evento (as escalações existentes serão mantidas)."
        self.order_fields(["events"])

    def clean(self):
        data = super().clean()
        events = data.get("events")
        if events is not None:
            count = len(events)
            if count > MAX_EVENTS:
                raise forms.ValidationError(f"Selecione até {MAX_EVENTS} eventos por vez.")
            if count * sum(self.quotas.values()) > MAX_BATCH_SLOTS:
                raise forms.ValidationError(f"Informe até {MAX_BATCH_SLOTS} vagas somadas no lote.")
        return data


def month_events(teams, month):
    next_month = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    start, end = [timezone.make_aware(datetime.combine(day, time.min)) for day in (month, next_month)]
    return events_for_teams(teams).exclude(guest_teams__in=teams).filter(
        start_at__gte=start, start_at__lt=end, start_at__gt=timezone.now(),
        status=Event.Status.SCHEDULED,
    ).filter(Q(is_published=False) | ~Q(regular_key="")).select_related("team__church").prefetch_related("guest_teams").order_by("start_at", "pk")


def month_snapshot(team, month, user, quotas, result):
    return {
        "team": team.pk, "month": month.isoformat(), "user": user.pk,
        "quotas": [[pk, number] for pk, number in sorted(quotas.items())],
        "events": [{**snapshot(item["event"], team, user, quotas, item["plan"]),
                    "title": item["event"].title} for item in result["events"]],
    }


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def monthly_roster(request):
    teams = teams_for(request.user, leaders_only=True).select_related("church").order_by("church__name", "name", "pk")
    first = teams.first()
    if first is None:
        raise PermissionDenied
    scope_data = request.GET if request.GET else {"team": first.pk, "month": timezone.localdate().strftime("%Y-%m")}
    scope = MonthScopeForm(scope_data, teams=teams)
    context = {"scope": scope, "max_events": MAX_EVENTS, "max_slots": MAX_BATCH_SLOTS}
    if not scope.is_valid():
        return render(request, "painel/monthly_roster.html", context)
    team = scope.cleaned_data["team"]
    month = scope.cleaned_data["month"]
    scoped_teams = teams.filter(pk=team.pk).order_by()
    events = month_events(scoped_teams, month)
    event_ids = list(events.values_list("pk", flat=True)[:MAX_EVENTS + 1])
    context.update({"team": team, "month": month, "has_events": bool(event_ids)})
    data = None
    approved = None
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "preview":
            data = request.POST
        elif action == "apply":
            try:
                approved = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=MAX_AGE)
                if (approved["team"], approved["month"], approved["user"]) != (team.pk, month.isoformat(), request.user.pk):
                    raise signing.BadSignature
                data = {"events": [item["event"] for item in approved["events"]],
                        **{f"role_{pk}": count for pk, count in approved["quotas"]}}
            except (signing.BadSignature, KeyError, ValueError, TypeError):
                return HttpResponseBadRequest("Prévia inválida ou expirada. Gere uma nova sugestão.")
        else:
            return HttpResponseBadRequest("Ação inválida.")

    functions = list(roster_functions_for_events(events, team))
    standard_roles, missing_roles = standard_formation(functions)
    known = {fn.pk for fn in functions}
    functions.extend(fn for fn in standard_roles if fn.pk not in known)
    standard_ids = {fn.pk for fn in standard_roles}
    functions.sort(key=lambda fn: (fn.pk not in standard_ids, fn.name.casefold(), fn.pk))
    form = MonthlyRosterForm(data, functions=functions, counts=Counter(), default_roles=standard_ids,
                             events=events, initial={"events": event_ids if len(event_ids) <= MAX_EVENTS else []})
    context.update({"form": form, "has_functions": bool(functions), "missing_standard_roles": missing_roles,
                    "standard_roles": standard_roles})
    if not form.is_bound:
        return render(request, "painel/monthly_roster.html", context)
    if not form.is_valid():
        if approved is not None:
            context["error"] = "Os eventos ou funções selecionados mudaram. Gere uma nova sugestão."
        return render(request, "painel/monthly_roster.html", context)
    selected_ids = [event.pk for event in form.cleaned_data["events"]]
    selected = list(events.filter(pk__in=selected_ids).order_by("pk").select_for_update(of=("self",)))
    if len(selected) != len(selected_ids):
        context["error"] = "A programação mudou. Gere uma nova sugestão."
        return render(request, "painel/monthly_roster.html", context)
    if approved is not None:
        # Same lock order as the single-event planner: events, then memberships.
        user_ids = TeamMember.objects.filter(team=team).order_by().values("user_id")
        list(TeamMember.objects.filter(user_id__in=user_ids).order_by("pk").select_for_update(of=("self",)))
        team = get_object_or_404(teams_for(request.user, leaders_only=True), pk=team.pk)
        # Recheck the event scope and dates after acquiring the locks.
        selected = list(month_events(teams_for(request.user, leaders_only=True).filter(pk=team.pk), month)
                        .filter(pk__in=selected_ids))
        if len(selected) != len(selected_ids):
            context["error"] = "A programação mudou. Gere uma nova sugestão."
            return render(request, "painel/monthly_roster.html", context)
    result = plan_month(selected, team, functions, form.quotas)
    current = month_snapshot(team, month, request.user, form.quotas, result)
    context["result"] = result
    if approved is not None:
        if current != approved:
            context["error"] = "A programação ou a disponibilidade mudou. Confira a nova sugestão antes de confirmar."
        elif result["additions"]:
            try:
                with transaction.atomic():
                    for item in result["events"]:
                        additions = []
                        for row in item["plan"]["rows"]:
                            assignment = EventAssignment(event=item["event"], member=row["member"],
                                                         function=row["function"], status=EventAssignment.Status.PENDING)
                            assignment.full_clean()
                            assignment.save()
                            additions.append(assignment)
                        cover_declines(item["event"], additions)
            except (ValidationError, IntegrityError):
                context["error"] = "Não foi possível aplicar o lote. Nenhuma escalação foi adicionada. Gere uma nova prévia."
                return render(request, "painel/monthly_roster.html", context)
            messages.success(request, f"{result['additions']} escalação(ões) adicionada(s) em {len(result['events'])} evento(s). O status de publicação dos eventos foi preservado.")
            return redirect(managed_calendar_url(month=month))
    if result["additions"]:
        context["token"] = signing.dumps(current, salt=SALT, compress=True)
    return render(request, "painel/monthly_roster.html", context)
