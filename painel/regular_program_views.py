"""Review regular calendar creation and explicitly selected test draft cleanup."""
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from datetime import date, datetime, time, timedelta
from collections import defaultdict
from equipe.permissions import teams_for
from django.db.models.deletion import ProtectedError, RestrictedError
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from escalas.models import Event, EventAssignment, SubstitutionRequest, WeeklyRotation
from escalas.regular_program import DEFAULTS, REHEARSAL_SLOTS, SLOTS, monthly_services, default_program_settings
from escalas.publication import manageable_events_for, valid_assignments
from escalas.rotation_roster import legacy_ebd, roles_for
from igrejas.models import Church
from musicas.models import EventSong
from notificacoes.models import EventUpdateNotice
from .rotation_views import ChurchScope, RotationScope, rotation_churches, managed_rotation_ids, require_admin
from .smart_roster_views import MAX_AGE

SALT = "louvor.regular-program.v1"
DRAFT_SALT = "louvor.month-empty-drafts.v1"
PUBLISH_SALT = "louvor.month-publish-empty.v1"


class ProgramForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.is_bound and not any(key.startswith("youth_") for key in self.data):
            # A form opened before this update has no Saturday fields.
            self.data = self.data.copy()
            for key, value in default_program_settings().items():
                if key.startswith("youth_"):
                    self.data[key] = self.initial.get(key, value)
        for key, _, label in SLOTS:
            self.fields[f"{key}_title"] = forms.CharField(label=f"{label} — nome", max_length=Event._meta.get_field("title").max_length, required=False, initial=label)
            for bound, display in (("start", "início"), ("end", "término")):
                field = f"{key}_{bound}"
                self.fields[field] = forms.TimeField(label=f"{label} — {display}",
                    input_formats=["%H:%M", "%H:%M:%S"], initial=DEFAULTS[field],
                    widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
        self.fields["rehearsal_minutes"] = forms.IntegerField(
            label="Antecedência do ensaio (minutos)", min_value=0, max_value=180, initial=60,
            help_text="Vale para o Culto Geral de Jovens no sábado e o culto de domingo à noite. Use 0 para desativar.",
        )

    def clean(self):
        data = super().clean()
        for slot, _, title in SLOTS:
            data[f"{slot}_title"] = data.get(f"{slot}_title") or title
            start, end = data.get(f"{slot}_start"), data.get(f"{slot}_end")
            if start is not None and end is not None and end <= start:
                self.add_error(f"{slot}_end", "O término deve ser posterior ao início.")
            if slot in REHEARSAL_SLOTS and start is not None and (data.get("rehearsal_minutes") or 0) > start.hour * 60 + start.minute:
                self.add_error("rehearsal_minutes", "O ensaio precisa começar no mesmo dia do culto.")
        if all(data.get(k) is not None for k in ("ebd_end", "evening_start", "rehearsal_minutes")):
            end, start = data["ebd_end"], data["evening_start"]
            if end.hour*60+end.minute > start.hour*60+start.minute-data["rehearsal_minutes"]:
                self.add_error("evening_start", "O culto da noite e seu ensaio não podem coincidir com a EBD.")
        return data


def stored_program(rule):
    saved = rule.program_settings if isinstance(rule.program_settings, dict) else {}
    defaults = default_program_settings()
    return {**defaults, **{k: v for k, v in saved.items() if k in defaults}}


def serialize_program(data):
    return {k: v.strftime("%H:%M") if isinstance(v, time) else v for k, v in data.items()}


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def recurring_settings(request):
    require_admin(request.user)
    churches = rotation_churches(request.user)
    first = churches.first()
    scope = ChurchScope(request.GET or ({"church": first.pk} if first else {}), churches=churches)
    context = {"scope": scope, "has_churches": first is not None}
    if first is None or not scope.is_valid():
        return render(request, "painel/recurring_settings.html", context)
    church = scope.cleaned_data["church"]
    rules = WeeklyRotation.objects.filter(church=church)
    if request.method == "POST":
        rules = rules.select_for_update(of=("self",))
    rule = get_object_or_404(rules)
    if not managed_rotation_ids(request.user, rule):
        raise PermissionDenied
    form = ProgramForm(request.POST if request.method == "POST" else None, initial=stored_program(rule))
    context.update({"rule": rule, "form": form})
    if request.method == "POST" and form.is_valid():
        rule.program_settings = serialize_program(form.cleaned_data)
        rule.save(update_fields=["program_settings"])
        messages.success(request, "Eventos recorrentes atualizados. Os cultos já criados não foram alterados.")
        return redirect(reverse("painel:recurring_settings") + f"?church={church.pk}")
    return render(request, "painel/recurring_settings.html", context)


def preview_program(rule, month, settings):
    events = Event.objects.filter(team__church_id=rule.church_id)
    results = []
    for row in monthly_services(month, settings, rule.anchor_monday, *rule.team_ids):
        for field in ("start", "end", "rehearsal"):
            if row[field] is not None:
                row[field] = timezone.make_aware(row[field])
        if (row["rehearsal"] or row["start"]) <= timezone.now():
            continue
        existing = events.filter(regular_key=row["key"]).order_by("pk").first()
        # Do not silently replace an existing service, rehearsal or congress.
        overlap = events.filter(status=Event.Status.SCHEDULED,
                                end_at__gt=row["rehearsal"] or row["start"]).filter(
            Event.arrives_before(row["end"])
        ).order_by("pk").first()
        row["existing"] = existing or overlap
        row["team_names"] = " + ".join({t.pk: t.name for t in (rule.worship_team, rule.first_base, rule.second_base)}[pk] for pk in row["teams"])
        results.append(row)
    return results


def signature(rule, month, user, form, rows):
    settings = serialize_program(form.cleaned_data)
    return {"rule": rule.pk, "church": rule.church_id, "month": month.isoformat(), "user": user.pk,
            "settings": settings, "rows": [[r["key"], r["title"], r["start"].isoformat(), r["end"].isoformat(),
                r["rehearsal"].isoformat() if r["rehearsal"] else None, r["communion"], list(r["teams"]),
                r["existing"].pk if r["existing"] else None] for r in rows]}


def empty_month_drafts(user, church, month, following):
    """Only untouched recurring drafts owned by a team the actor manages."""
    start, end = (timezone.make_aware(datetime.combine(day, time.min)) for day in (month, following))
    return Event.objects.filter(
        team__in=teams_for(user, leaders_only=True), team__church=church,
        is_published=False, status=Event.Status.SCHEDULED,
        start_at__gt=timezone.now(), start_at__gte=start, start_at__lt=end,
        location="", notes="",
    ).exclude(regular_key="").exclude(guest_teams__isnull=False).exclude(
        pk__in=EventAssignment.objects.values("event_id"),
    ).exclude(pk__in=EventSong.objects.values("event_id")).exclude(
        pk__in=EventUpdateNotice.objects.values("event_id"),
    ).exclude(pk__in=SubstitutionRequest.objects.values("event_id"))


def delete_empty_month_drafts(request, church, month, following):
    """Delete only the explicitly previewed IDs, rechecking under event locks."""
    target = reverse("painel:regular_program") + f"?church={church.pk}&month={month:%Y-%m}"
    try:
        data = signing.loads(request.POST.get("draft_token", ""), salt=DRAFT_SALT, max_age=MAX_AGE)
        if (data["church"], data["month"], data["user"]) != (church.pk, month.isoformat(), request.user.pk):
            raise signing.BadSignature
        ids = data["ids"]
        if not isinstance(ids, list) or not ids or len(ids) > 100 or len(ids) != len(set(ids)):
            raise signing.BadSignature
    except (signing.BadSignature, KeyError, ValueError, TypeError):
        return HttpResponseBadRequest("Confirmação de exclusão inválida ou expirada.")
    if request.POST.get("confirm_empty") != "1":
        messages.error(request, "Confirme a exclusão dos rascunhos vazios antes de continuar.")
        return redirect(target)
    locked = list(Event.objects.filter(pk__in=ids).order_by("pk").select_for_update(of=("self",)))
    eligible = set(empty_month_drafts(request.user, church, month, following).filter(pk__in=ids).values_list("pk", flat=True))
    if len(locked) != len(ids) or eligible != set(ids):
        messages.error(request, "Os rascunhos mudaram. Nada foi excluído; confira a lista novamente.")
        return redirect(target)
    try:
        with transaction.atomic():
            for event in locked:
                event.delete()
    except (ProtectedError, RestrictedError, IntegrityError):
        messages.error(request, "Existem registros vinculados. Nenhum rascunho foi excluído.")
    else:
        messages.success(request, f"{len(ids)} rascunho(s) vazio(s) excluído(s). As escalas iniciadas foram preservadas.")
    return redirect(target)


def publishable_empty_services(user, church, month, following):
    start, end = (timezone.make_aware(datetime.combine(day, time.min)) for day in (month, following))
    return Event.objects.filter(
        team__in=teams_for(user, leaders_only=True), team__church=church,
        status=Event.Status.SCHEDULED, is_published=False, event_type=Event.EventType.SERVICE,
        start_at__gt=timezone.now(), start_at__gte=start, start_at__lt=end,
    ).exclude(regular_key="").exclude(pk__in=EventAssignment.objects.values("event_id"))


def publish_empty_services(request, church, month, following):
    target = reverse("painel:regular_program") + f"?church={church.pk}&month={month:%Y-%m}"
    try:
        data = signing.loads(request.POST.get("publish_token", ""), salt=PUBLISH_SALT, max_age=MAX_AGE)
        if (data["church"], data["month"], data["user"]) != (church.pk, month.isoformat(), request.user.pk):
            raise signing.BadSignature
        ids = data["ids"]
        if not isinstance(ids, list) or not ids or len(ids) > 100 or len(set(ids)) != len(ids):
            raise signing.BadSignature
    except (signing.BadSignature, KeyError, ValueError, TypeError):
        return HttpResponseBadRequest("Confirmação de publicação inválida ou expirada.")
    locked = list(Event.objects.filter(pk__in=ids).order_by("pk").select_for_update(of=("self",)))
    eligible = set(publishable_empty_services(request.user, church, month, following)
                   .filter(pk__in=ids).values_list("pk", flat=True))
    if len(locked) != len(ids) or eligible != set(ids):
        messages.error(request, "Os cultos mudaram. Nada foi publicado; confira a lista novamente.")
    else:
        for event in locked:
            event.is_published = True
            event.save(update_fields=["is_published"])
        messages.success(request, f"{len(ids)} culto(s) publicado(s). As escalas poderão ser montadas depois.")
    return redirect(target)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def regular_program(request):
    churches = rotation_churches(request.user)
    first = churches.first()
    if not first and not request.user.is_superuser and not teams_for(request.user, leaders_only=True).exists():
        raise PermissionDenied
    scope = RotationScope(request.GET or ({"church": first.pk, "month": timezone.localdate().strftime("%Y-%m")} if first else {}), churches=churches)
    context = {"scope": scope, "has_churches": first is not None, "multiple_churches": churches.count() > 1}
    if not first or not scope.is_valid():
        return render(request, "painel/regular_program.html", context)
    church, month = scope.cleaned_data["church"], scope.cleaned_data["month"]
    rules = WeeklyRotation.objects.filter(church=church)
    if request.method == "POST":
        rules = rules.select_for_update(of=("self",))
    rule = get_object_or_404(rules)
    if not managed_rotation_ids(request.user, rule):
        raise PermissionDenied
    managed = managed_rotation_ids(request.user, rule)
    reviewing = request.GET.get("revisar") == "1" and request.method == "GET"
    previous = (month - timedelta(days=1)).replace(day=1)
    following = date(month.year + (month.month == 12), month.month % 12 + 1, 1)
    context.update({"rule": rule, "month": month, "reviewing": reviewing,
                    "previous_month": previous if previous >= timezone.localdate().replace(day=1) else None,
                    "next_month": following if following.year < 9999 else None})
    try:
        rule.full_clean()
    except ValidationError:
        context["error"] = "Revise as regras do rodízio: existem equipes ou funções inválidas."
        return render(request, "painel/regular_program.html", context)
    if request.method == "POST" and request.POST.get("action") == "delete_empty_drafts":
        return delete_empty_month_drafts(request, church, month, following)
    if request.method == "POST" and request.POST.get("action") == "publish_empty_services":
        return publish_empty_services(request, church, month, following)
    data = stored_program(rule)
    approved = None
    action = request.POST.get("action") if request.method == "POST" else None
    if request.method == "POST":
        if action == "preview":
            # Legacy batch forms may specify their own times. Leaders always use the saved program.
            if request.user.is_superuser:
                data = request.POST
        elif action in ("apply", "manual", "create_services", "automatic", "edit_slot"):
            try:
                approved = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=MAX_AGE)
                if (approved["rule"], approved["church"], approved["month"], approved["user"]) != (rule.pk, church.pk, month.isoformat(), request.user.pk):
                    raise signing.BadSignature
                if action == "apply" and request.user.is_superuser:
                    data = approved["settings"]
            except (signing.BadSignature, KeyError, ValueError, TypeError):
                return HttpResponseBadRequest("Prévia inválida ou expirada.")
        else:
            return HttpResponseBadRequest("Ação inválida.")
    form = ProgramForm(data)
    context["form"] = form
    if not form.is_valid():
        context["error"] = (
            "Revise os horários em Eventos recorrentes antes de montar o mês."
            if request.user.is_superuser else "Peça ao administrador para revisar os horários dos cultos."
        )
        return render(request, "painel/regular_program.html", context)
    rows = preview_program(rule, month, form.cleaned_data)
    current = signature(rule, month, request.user, form, rows)
    month_start, month_end = (timezone.make_aware(datetime.combine(day, time.min)) for day in (month, following))
    managed_events = manageable_events_for(request.user).filter(
        team__church=church, status=Event.Status.SCHEDULED, start_at__gt=timezone.now(),
        start_at__gte=month_start, start_at__lt=month_end,
    ).select_related("team").prefetch_related("additional_teams", "guest_teams").order_by("start_at", "pk")
    existing_ids = {r["existing"].pk for r in rows if r["existing"]}
    managed_by_id = {e.pk: e for e in managed_events}
    cards = []
    used_events = set()
    can_suggest = False
    filled_by_event = defaultdict(set)
    for event_id, team_id, function_id in valid_assignments(EventAssignment.objects.filter(
            event_id__in=managed_by_id, member__team_id__in=managed,
            member__is_active=True, member__removed_at__isnull=True, member__user__is_active=True,
            member__team__is_active=True, function__is_active=True,
            status__in=(EventAssignment.Status.PENDING, EventAssignment.Status.CONFIRMED),
    )).values_list("event_id", "member__team_id", "function_id"):
        filled_by_event[event_id].add((team_id, function_id))

    def required_progress(card, team_ids, event=None):
        local = managed.intersection(team_ids)
        if event:
            local.difference_update(event.guest_team_ids)
        required = {(team_id, fn.pk) for team_id in local
                    for fn, optional in roles_for(rule, team_id, False) if not optional}
        if required:
            filled = len(required & filled_by_event[event.pk]) if event else 0
            card.update({"filled": filled, "total": len(required),
                         "progress": 100 * filled // len(required),
                         "completion": "Completa" if filled == len(required) else "Parcial" if filled else "Pendente"})

    for row in rows:
        event = row["existing"]
        row["manageable"] = managed_by_id.get(event.pk) if event else None
        row["registered"] = bool(event and event.regular_key == row["key"])
        row["cancelled"] = bool(row["registered"] and event.status == Event.Status.CANCELLED)
        card = {**row, "can_create": not event and bool(managed.intersection(row["teams"]))}
        if row["manageable"]:
            e = row["manageable"]
            if e.pk in used_events:
                continue
            used_events.add(e.pk)
            team_ids = {t.pk for t in e.participating_teams}
            card.update({"start": e.start_at, "end": e.end_at, "title": e.title,
                         "communion": e.is_communion, "team_names": e.team_names,
                         "rehearsal": e.effective_rehearsal, "event": e})
            if row["registered"] and (team_ids == set(row["teams"]) or legacy_ebd(rule, e, team_ids, row["teams"])):
                required_progress(card, row["teams"], e)
                if card.get("filled", 0) < card.get("total", 0):
                    can_suggest = True
        elif card["can_create"]:
            required_progress(card, row["teams"])
        cards.append(card)
    other_events = [e for e in managed_by_id.values() if e.pk not in existing_ids]
    for e in other_events:
        cards.append({"event": e, "start": e.start_at, "end": e.end_at,
                      "title": e.title, "communion": e.is_communion,
                      "team_names": e.team_names, "rehearsal": e.effective_rehearsal,
                      "special": not bool(e.regular_key)})
    cards.sort(key=lambda c: (c["start"], c["event"].pk if c.get("event") else 0))
    context.update({"rows": rows, "count": sum(not r["existing"] for r in rows),
                    "other_events": other_events, "cards": cards, "can_suggest": can_suggest,
                    "review_cards": [c for c in cards if c.get("event") and not c["event"].is_published]})
    # Virtual calendar slots are not persisted drafts. They are now created
    # explicitly in a batch, separate from assignment suggestions.
    owner_team_ids = set(teams_for(request.user, leaders_only=True).values_list("pk", flat=True))
    saved_cards = [c for c in cards if c.get("event")]
    for card in saved_cards:
        event = card["event"]
        card["can_delete"] = not event.is_published and event.team_id in owner_team_ids
    pending_count = sum(not row["existing"] for row in rows)
    context.update({"saved_cards": saved_cards, "pending_count": pending_count})
    if not reviewing:
        publishable = list(publishable_empty_services(request.user, church, month, following).order_by("start_at", "pk")[:100])
        if publishable:
            context["publishable_services"] = publishable
            context["publish_token"] = signing.dumps({"church": church.pk, "month": month.isoformat(),
                "user": request.user.pk, "ids": [e.pk for e in publishable]}, salt=PUBLISH_SALT, compress=True)
        empty_drafts = list(empty_month_drafts(request.user, church, month, following).select_related("team").order_by("start_at", "pk")[:100])
        context["empty_drafts"] = empty_drafts
        if empty_drafts:
            context["draft_token"] = signing.dumps({"church": church.pk, "month": month.isoformat(),
                "user": request.user.pk, "ids": [e.pk for e in empty_drafts]}, salt=DRAFT_SALT, compress=True)
    context["token"] = signing.dumps(current, salt=SALT, compress=True)
    if approved is not None:
        if approved != current:
            context["error"] = "A programação mudou. Revise a nova prévia."
        else:
            query = f"?church={church.pk}&month={month:%Y-%m}"
            if action == "automatic":
                # A preview must never create events. The explicit creation
                # action above the calendar is the only new UI entry point.
                if not can_suggest:
                    messages.info(request, "Crie os cultos do mês antes de sugerir integrantes. Caso já existam, confira se há vagas disponíveis para suas equipes.")
                    return redirect(reverse("painel:regular_program") + query)
                return redirect(reverse("painel:rotation_month") + query + "&regular=1&auto=1")
            selected_rows = rows
            if action == "edit_slot":
                selected_rows = [r for r in rows if r["key"] == request.POST.get("slot")]
                if len(selected_rows) != 1 or selected_rows[0]["existing"]:
                    return HttpResponseBadRequest("Culto inválido ou já cadastrado. Atualize o mês.")
                if not managed.intersection(selected_rows[0]["teams"]):
                    raise PermissionDenied
            created = []
            try:
                with transaction.atomic():
                    for row in selected_rows:
                        if row["existing"]:
                            continue
                        event = Event(team_id=row["teams"][0], title=row["title"],
                            event_type=Event.EventType.SERVICE, start_at=row["start"], end_at=row["end"],
                            rehearsal_start_at=row["rehearsal"], regular_key=row["key"], is_communion=row["communion"])
                        event.full_clean(); event.save()
                        event.additional_teams.set(row["teams"][1:])
                        created.append(event)
            except (ValidationError, IntegrityError):
                context["error"] = "Não foi possível criar a programação. Nenhum evento foi salvo."
                return render(request, "painel/regular_program.html", context)
            if created:
                messages.success(request, f"{len(created)} culto(s) criado(s) em rascunho.")
            if action == "edit_slot":
                return redirect(reverse("painel:event_detail", args=[created[0].pk]) + "?montagem=1")
            if action == "create_services":
                if not created:
                    messages.info(request, "Todos os cultos previstos já estão cadastrados.")
                return redirect(reverse("painel:regular_program") + query)
            if action == "manual":
                return redirect(reverse("painel:regular_program") + query + "&manual=1")
            return redirect(reverse("painel:rotation_month") + query)
    return render(request, "painel/regular_program.html", context)


def cleanable_events(church):
    # Never infer which existing events are tests. Only selected legacy drafts
    # without evidence of publication, response or substitution can be removed.
    return Event.objects.filter(team__church=church, is_published=False, regular_key="",
        status=Event.Status.SCHEDULED).exclude(guest_teams__isnull=False).exclude(pk__in=EventUpdateNotice.objects.values("event_id")).exclude(
        pk__in=EventAssignment.objects.exclude(status=EventAssignment.Status.PENDING).values("event_id")).exclude(
        pk__in=EventAssignment.objects.filter(notice_read__isnull=False).values("event_id")).exclude(
        pk__in=SubstitutionRequest.objects.values("event_id")).order_by("start_at", "pk")


class CleanupForm(forms.Form):
    events = forms.ModelMultipleChoiceField(label="Rascunhos de teste a excluir", queryset=Event.objects.none(),
        widget=forms.CheckboxSelectMultiple)
    confirm = forms.CharField(label="Digite EXCLUIR para confirmar", max_length=20)

    def __init__(self, *args, events, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["events"].queryset = events
        self.fields["events"].label_from_instance = lambda e: f"#{e.pk} · {timezone.localtime(e.start_at):%d/%m/%Y %H:%M} · {e.title} · {e.team.name}"

    def clean_confirm(self):
        if self.cleaned_data["confirm"] != "EXCLUIR":
            raise forms.ValidationError("Digite EXCLUIR exatamente.")
        return "EXCLUIR"

    def clean_events(self):
        events = self.cleaned_data["events"]
        if len(events) > 100:
            raise forms.ValidationError("Selecione até 100 rascunhos por vez.")
        return events


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
@transaction.atomic
def cleanup_test_events(request):
    require_admin(request.user)
    churches = Church.objects.filter(is_active=True).order_by("name", "pk")
    first = churches.first()
    scope = ChurchScope(request.GET or ({"church": first.pk} if first else {}), churches=churches)
    context = {"scope": scope, "has_churches": first is not None}
    if not first or not scope.is_valid():
        return render(request, "painel/cleanup_test_events.html", context)
    church = scope.cleaned_data["church"]
    events = cleanable_events(church).select_related("team")
    form = CleanupForm(request.POST if request.method == "POST" else None, events=events)
    context.update({"form": form, "church": church, "has_events": events.exists()})
    if form.is_bound and form.is_valid():
        ids = list(form.cleaned_data["events"].values_list("pk", flat=True))
        locked = list(Event.objects.filter(pk__in=ids).order_by("pk").select_for_update(of=("self",)))
        if len(locked) != len(ids) or set(cleanable_events(church).filter(pk__in=ids).values_list("pk", flat=True)) != set(ids):
            context["error"] = "A situação dos eventos mudou. Nada foi excluído."
        else:
            try:
                with transaction.atomic():
                    for event in locked:
                        EventSong.objects.filter(event=event).delete()
                        EventAssignment.objects.filter(event=event).delete()
                        event.delete()
            except (ProtectedError, RestrictedError, IntegrityError):
                context["error"] = "Existem registros protegidos. Nenhum evento foi excluído."
            else:
                messages.success(request, f"{len(ids)} rascunho(s) excluído(s). Histórico e biblioteca preservados.")
                return redirect(reverse("painel:cleanup_test_events") + f"?church={church.pk}")
    return render(request, "painel/cleanup_test_events.html", context)
