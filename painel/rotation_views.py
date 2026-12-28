"""Global administrator only: permanent rotation rules and reviewed draft batches."""
from datetime import date, datetime, time

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from equipe.permissions import teams_for
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from equipe.models import MinistryFunction, Team, TeamMember
from igrejas.models import Church
from escalas.substitutions import cover_declines
from escalas.models import Event, EventAssignment, WeeklyRotation
from escalas.rotation_logic import week_start
from escalas.rotation_roster import MAX_EVENTS, desired_teams, event_formation, plan_rotation
from .month_navigation import managed_calendar_url
from .smart_roster_views import MAX_AGE

SALT = "louvor.weekly-rotation.v1"
RULE_FIELDS = ("worship_team", "first_base", "second_base", "anchor_monday",
               *(name for name, _, _, _ in WeeklyRotation.ROLE_SPECS))


def require_admin(user):
    if not user.is_active or not user.is_superuser:
        raise PermissionDenied


class WeeklyRotationForm(forms.ModelForm):
    class Meta:
        model = WeeklyRotation
        fields = RULE_FIELDS
        widgets = {"anchor_monday": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}

    def __init__(self, *args, church, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.church = church
        teams = Team.objects.filter(church=church, is_active=True).order_by("name", "pk")
        for field in ("worship_team", "first_base", "second_base"):
            self.fields[field].queryset = teams
        self.fields["anchor_monday"].help_text = "A primeira base corresponde a esta segunda-feira até o domingo seguinte. A alternância não reinicia no próximo mês."
        for name, label, category, aliases in WeeklyRotation.ROLE_SPECS:
            field = self.fields[name]
            field.label = label
            field.queryset = MinistryFunction.objects.filter(category=category, is_active=True).order_by("name", "pk")
            if not self.instance.pk:
                matches = [fn for fn in field.queryset if fn.name.strip().casefold() in aliases]
                if matches:
                    self.initial[name] = min(matches, key=lambda fn: (aliases.index(fn.name.strip().casefold()), fn.pk)).pk
        self.fields["acoustic"].empty_label = "Não sugerir violão"
        self.fields["acoustic"].help_text = "Se configurado, o violão só será sugerido após as vagas obrigatórias."
        if not self.instance.pk:
            self.initial["anchor_monday"] = week_start(timezone.localdate())


class ChurchScope(forms.Form):
    church = forms.ModelChoiceField(queryset=Church.objects.none(), label="Igreja")

    def __init__(self, *args, churches, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["church"].queryset = churches


class RotationScope(ChurchScope):
    month = forms.DateField(label="Mês", input_formats=["%Y-%m"],
                            widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}))

    def clean_month(self):
        month = self.cleaned_data["month"].replace(day=1)
        if month < timezone.localdate().replace(day=1) or month.year >= 9999:
            raise forms.ValidationError("Selecione o mês atual ou um mês futuro válido.")
        return month


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def rotation_settings(request):
    require_admin(request.user)
    churches = Church.objects.filter(is_active=True).order_by("name", "pk")
    first = churches.first()
    scope = ChurchScope(request.GET or ({"church": first.pk} if first else {}), churches=churches)
    context = {"scope": scope, "has_churches": first is not None}
    if first is None or not scope.is_valid():
        return render(request, "painel/rotation_settings.html", context)
    church = scope.cleaned_data["church"]
    if request.method == "POST":
        church = get_object_or_404(churches.select_for_update(of=("self",)), pk=church.pk)
    rules = WeeklyRotation.objects.filter(church=church)
    if request.method == "POST":
        rules = rules.select_for_update(of=("self",))
    instance = rules.first() or WeeklyRotation(church=church)
    form = WeeklyRotationForm(request.POST if request.method == "POST" else None, church=church, instance=instance)
    leadership = []
    if instance.pk:
        for team in (instance.worship_team, instance.first_base, instance.second_base):
            leaders = TeamMember.objects.filter(team=team, access_level=TeamMember.AccessLevel.LEADER,
                is_active=True, removed_at__isnull=True, user__is_active=True).select_related("user").order_by("user__first_name", "user__last_name", "pk")
            leadership.append({"team": team, "leaders": [m.user.get_full_name() or m.user.username for m in leaders]})
    context.update({"church": church, "form": form, "configured": instance.pk is not None, "leadership": leadership})
    if form.is_bound and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error(None, "A configuração mudou. Atualize a página e tente novamente.")
        else:
            messages.success(request, "Rodízio salvo. Nenhum evento foi alterado.")
            return redirect(reverse("painel:regular_program") + f"?church={church.pk}&month={timezone.localdate():%Y-%m}")
    return render(request, "painel/rotation_settings.html", context)


def month_events(rule, month):
    next_month = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    start, end = [timezone.make_aware(datetime.combine(day, time.min)) for day in (month, next_month)]
    # Do not guess from titles. Only regular services on Fri/Sat/Sun qualify.
    return Event.objects.filter(team__church_id=rule.church_id, team_id__in=rule.team_ids,
        start_at__gte=start, start_at__lt=end, start_at__gt=timezone.now(), start_at__week_day__in=(1, 6, 7),
        status=Event.Status.SCHEDULED, event_type=Event.EventType.SERVICE,
    ).filter(Q(is_published=False) | ~Q(regular_key="")).select_related("team__church").prefetch_related("additional_teams", "guest_teams").order_by("start_at", "pk")


class RotationEventField(forms.ModelMultipleChoiceField):
    def __init__(self, *args, rule, **kwargs):
        self.rule = rule
        self.team_names = {t.pk: t.name for t in (rule.worship_team, rule.first_base, rule.second_base)}
        super().__init__(*args, **kwargs)

    def label_from_instance(self, event):
        target = " + ".join(self.team_names[pk] for pk in desired_teams(self.rule, event)
                            if pk not in event.guest_team_ids)
        return f"{timezone.localtime(event.start_at):%d/%m %H:%M} · {event.title} · {target}"


class RotationMonthForm(forms.Form):
    def __init__(self, *args, events, rule, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["events"] = RotationEventField(label="Cultos disponíveis", queryset=events,
                                                   rule=rule, widget=forms.CheckboxSelectMultiple)
        if rule.acoustic_id:
            self.fields["include_acoustic"] = forms.BooleanField(label="Sugerir violão quando possível", required=False, initial=True)

    def clean_events(self):
        events = self.cleaned_data["events"]
        if len(events) > MAX_EVENTS:
            raise forms.ValidationError(f"Selecione até {MAX_EVENTS} cultos por lote.")
        return events


def rule_signature(rule):
    return [getattr(rule, field + "_id") if field != "anchor_monday" else rule.anchor_monday.isoformat()
            for field in RULE_FIELDS]


def signature(rule, month, user, selected, include_acoustic, result):
    return {
        "rule": rule.pk, "church": rule.church_id, "user": user.pk, "month": month.isoformat(),
        "configuration": rule_signature(rule), "selected": sorted(e.pk for e in selected),
        "include_acoustic": include_acoustic,
        "events": [{"id": item["event"].pk, "title": item["event"].title, "published": item["event"].is_published,
                    "start": item["event"].start_at.isoformat(), "end": item["event"].end_at.isoformat(),
                    "arrival": item["event"].arrival_at.isoformat(),
                    "formation": {k: list(v) if isinstance(v, tuple) else v for k, v in item["formation"].items()},
                    "rows": [[r["member"].pk, r["function"].pk, bool(r.get("repeat_day")), bool(r.get("repeat_sunday"))] for r in item["rows"]],
                    "summary": [[r["team"].pk, r["function"].pk, r["optional"], r["existing"], r["suggested"], r["missing"]]
                                for r in item["summary"]]}
                   for item in result["events"]],
    }


def rotation_churches(user):
    churches = Church.objects.filter(is_active=True, weekly_rotation__isnull=False)
    if user.is_superuser:
        return churches.order_by("name", "pk")
    ids = teams_for(user, leaders_only=True).order_by().values("pk")
    return churches.filter(Q(weekly_rotation__worship_team_id__in=ids) |
                           Q(weekly_rotation__first_base_id__in=ids) |
                           Q(weekly_rotation__second_base_id__in=ids)).order_by("name", "pk")


def managed_rotation_ids(user, rule):
    return set(teams_for(user, leaders_only=True).filter(pk__in=rule.team_ids).values_list("pk", flat=True))


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def rotation_month(request):
    if not teams_for(request.user, leaders_only=True).exists() and not request.user.is_superuser:
        raise PermissionDenied
    churches = rotation_churches(request.user)
    first = churches.first()
    scope = RotationScope(request.GET or ({"church": first.pk, "month": timezone.localdate().strftime("%Y-%m")} if first else {}), churches=churches)
    context = {"scope": scope, "has_churches": first is not None, "max_events": MAX_EVENTS}
    if first is None or not scope.is_valid():
        return render(request, "painel/rotation_month.html", context)
    church, month = scope.cleaned_data["church"], scope.cleaned_data["month"]
    rules = WeeklyRotation.objects.filter(church=church)
    if request.method == "POST":
        rules = rules.select_for_update(of=("self",))
    rule = get_object_or_404(rules)
    managed = managed_rotation_ids(request.user, rule)
    if not managed:
        raise PermissionDenied
    context.update({"rule": rule, "month": month, "managed_names": list(Team.objects.filter(pk__in=managed).values_list("name", flat=True))})
    try:
        rule.full_clean()
    except ValidationError:
        context["error"] = "A configuração tem equipes ou funções inválidas ou inativas. Revise as regras antes de montar escalas."
        return render(request, "painel/rotation_month.html", context)

    all_events = month_events(rule, month)
    regular_only = request.GET.get("regular") == "1"
    context["regular_only"] = regular_only
    if regular_only:
        all_events = all_events.exclude(regular_key="")
    # Exclude manual/special formations and incompatible populated events from
    # the selection. Recheck all selected events under locks before applying.
    eligible = []
    skipped = []
    for event in all_events:
        formation = event_formation(rule, event)
        if formation.get("error"):
            if request.user.is_superuser or managed.intersection(t.pk for t in event.participating_teams):
                skipped.append({"event": event, "reason": formation["error"]})
        elif managed.intersection(formation["team_ids"]):
            if formation["changed"] and (event.is_published or regular_only or not request.user.is_superuser):
                if managed.intersection(t.pk for t in event.participating_teams):
                    skipped.append({"event": event, "reason": "A formação deste culto difere do rodízio. Confira as equipes manualmente."})
            else:
                eligible.append(event.pk)
    events = all_events.filter(pk__in=eligible)
    context.update({"has_events": bool(eligible), "skipped": skipped})
    data, approved = None, None
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "preview":
            data = request.POST
        elif action == "apply":
            try:
                approved = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=MAX_AGE)
                if (approved["rule"], approved["church"], approved["user"], approved["month"]) != (rule.pk, church.pk, request.user.pk, month.isoformat()):
                    raise signing.BadSignature
                data = {"events": approved["selected"], "include_acoustic": approved["include_acoustic"]}
            except (signing.BadSignature, KeyError, ValueError, TypeError):
                return HttpResponseBadRequest("Prévia inválida ou expirada. Gere uma nova sugestão.")
        else:
            return HttpResponseBadRequest("Ação inválida.")
    if request.method == "GET" and regular_only and request.GET.get("auto") == "1" and 0 < len(eligible) <= MAX_EVENTS:
        data = {"events": eligible, "include_acoustic": bool(rule.acoustic_id)}
    form = RotationMonthForm(data, events=events, rule=rule,
                             initial={"events": eligible if len(eligible) <= MAX_EVENTS else []})
    context["form"] = form
    if not form.is_bound:
        return render(request, "painel/rotation_month.html", context)
    if not form.is_valid():
        if approved is not None:
            context["error"] = "Os eventos ou a configuração mudaram. Gere uma nova sugestão."
        return render(request, "painel/rotation_month.html", context)
    ids = [e.pk for e in form.cleaned_data["events"]]
    # Avoid combining a nullable join with row locking; use ordered event PKs.
    selection = all_events.filter(pk__in=ids).order_by("pk")
    if request.method == "POST":
        selection = selection.select_for_update(of=("self",))
    selected = list(selection)
    if len(selected) != len(ids):
        context["error"] = "A programação mudou. Gere uma nova sugestão."
        return render(request, "painel/rotation_month.html", context)
    if approved is not None:
        user_ids = TeamMember.objects.filter(team_id__in=rule.team_ids).order_by().values("user_id")
        list(TeamMember.objects.filter(user_id__in=user_ids).order_by("pk").select_for_update(of=("self",)))
        # Refresh the event and M2M snapshots after locking.
        selected = list(all_events.filter(pk__in=ids))
        if len(selected) != len(ids):
            context["error"] = "A programação mudou. Gere uma nova sugestão."
            return render(request, "painel/rotation_month.html", context)
    include_acoustic = bool(form.cleaned_data.get("include_acoustic"))
    # The joint solver reserves people for the other team, but only the
    # authorized team's proposals are displayed and saved. Recompute every time.
    if not request.user.is_superuser:
        managed = managed_rotation_ids(request.user, rule)
    for event in selected:
        formation = event_formation(rule, event)
        incompatible = formation.get("error") or formation.get("changed")
        if not request.user.is_superuser and (incompatible or not managed.intersection(formation["team_ids"])):
            raise PermissionDenied
        if (regular_only or event.is_published) and incompatible:
            context["error"] = "A formação dos cultos mudou. Revise o mês antes de aplicar."
            return render(request, "painel/rotation_month.html", context)
    result = plan_rotation(rule, selected, include_acoustic=include_acoustic)
    if not request.user.is_superuser:
        for item in result["events"]:
            item["rows"] = [row for row in item["rows"] if row["member"].team_id in managed]
            item["summary"] = [row for row in item["summary"] if row["team"].pk in managed]
            item["missing"] = sum(bool(row["missing"] and not row["optional"]) for row in item["summary"])
        result["additions"] = sum(len(item["rows"]) for item in result["events"])
        result["missing"] = sum(item["missing"] for item in result["events"])
    current = signature(rule, month, request.user, selected, include_acoustic, result)
    context["result"] = result
    context["includes_published"] = any(e.is_published for e in selected)
    for item in result["events"]:
        suggestions = {(r["member"].team_id, r["function"].pk): r for r in item["rows"]}
        for row in item["summary"]:
            suggestion = suggestions.get((row["team"].pk, row["function"].pk))
            user = suggestion["member"].user if suggestion else None
            row["candidate"] = (user.get_full_name() or user.get_username()) if user else ""
            row["repeat_day"] = bool(suggestion and suggestion.get("repeat_day"))
            row["repeat_sunday"] = bool(suggestion and suggestion.get("repeat_sunday"))
        # Show important warnings while the details of each event are closed.
        item["repeat_count"] = sum(bool(row["repeat_day"]) for row in item["summary"])
        item["repeat_sunday_count"] = sum(bool(row["repeat_sunday"]) for row in item["summary"])
    if approved is not None:
        if approved != current:
            context["error"] = "A configuração, programação ou disponibilidade mudou. Revise a nova sugestão."
        elif result["additions"] or result["changes"]:
            try:
                with transaction.atomic():
                    for item in result["events"]:
                        event, formation = item["event"], item["formation"]
                        if formation.get("error"):
                            continue
                        if formation["changed"]:
                            if event.is_published or not request.user.is_superuser:
                                raise PermissionDenied
                            if event.team_id != formation["primary"]:
                                event.team_id = formation["primary"]
                                event.save(update_fields=["team"])
                            event.additional_teams.set(formation["additional"])
                        additions = []
                        for row in item["rows"]:
                            if row["member"].team_id not in managed:
                                raise PermissionDenied
                            assignment = EventAssignment(event=event, member=row["member"],
                                                         function=row["function"], status=EventAssignment.Status.PENDING)
                            assignment.full_clean()
                            assignment.save()
                            additions.append(assignment)
                        cover_declines(event, additions)
            except (ValidationError, IntegrityError):
                context["error"] = "Não foi possível aplicar o lote. Nenhuma alteração foi salva. Gere uma nova prévia."
                return render(request, "painel/rotation_month.html", context)
            messages.success(request, f"{result['additions']} escalação(ões) adicionada(s) e {result['changes']} formação(ões) ajustada(s). O status de publicação dos eventos foi preservado.")
            if regular_only:
                return redirect(reverse("painel:regular_program") + f"?church={church.pk}&month={month:%Y-%m}")
            return redirect(managed_calendar_url(month=month))
    if result["additions"] or result["changes"]:
        context["token"] = signing.dumps(current, salt=SALT, compress=True)
    return render(request, "painel/rotation_month.html", context)
