from datetime import datetime, time

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from equipe.models import Team, TeamMember
from equipe.permissions import can_manage_team, teams_for
from escalas.models import Event, EventAssignment, SubstitutionRequest
from escalas.substitutions import close_pending_for_assignment, cover_declines, eligible_for_role
from escalas.publication import (
    visible_events_for, manageable_events_for, managed_participants,
    own_future_assignments, valid_assignments, agenda_events_for, readable_events_for,
)
from notificacoes.models import EventUpdateNotice
from notificacoes.services import notify_assigned

from .guest_teams import guest_controls, remove_slot
from .calendar_views import managed_drafts, next_month
from .event_reuse import can_reuse
from .month_navigation import event_detail_url, month_mode, month_url
from .agenda_forms import AssignmentForm, EventForm
from .list_pagination import pagination_context
from .event_presentation import role_icon
from .event_coordination import confirmation_panel, active_roster_entry
from .repertoire_views import event_items
from usuarios.models import MemberProfilePhoto


class AgendaHistoryForm(forms.Form):
    mes = forms.DateField(label="Mês", required=False, input_formats=["%Y-%m"],
                          widget=forms.DateInput(format="%Y-%m", attrs={"type": "month"}))
    equipe = forms.ModelChoiceField(label="Equipe", required=False, queryset=Team.objects.none(),
                                    empty_label="Todas as equipes")

    def __init__(self, *args, assignments, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["equipe"].queryset = Team.objects.filter(
            pk__in=assignments.order_by().values("member__team_id")
        ).order_by("name", "pk")

    def clean_mes(self):
        month = self.cleaned_data["mes"]
        if month and not 1900 <= month.year <= 2100:
            raise forms.ValidationError("Informe um mês válido.")
        return month


def personal_history(request, now):
    # History belongs to the account, even if a past membership has since
    # been deactivated. Never expand access to other people's assignments.
    assignments = valid_assignments(EventAssignment.objects.filter(
        member__user=request.user, event__is_published=True, event__end_at__lte=now,
    ))
    form = AgendaHistoryForm(request.GET, assignments=assignments)
    if form.is_valid():
        month = form.cleaned_data["mes"]
        if month:
            start, end = (timezone.make_aware(datetime.combine(day, time.min))
                          for day in (month, next_month(month)))
            assignments = assignments.filter(event__start_at__gte=start, event__start_at__lt=end)
        if form.cleaned_data["equipe"]:
            assignments = assignments.filter(member__team=form.cleaned_data["equipe"])
    else:
        assignments = assignments.none()
    events = Event.objects.filter(
        Exists(assignments.filter(event_id=OuterRef("pk")))
    ).order_by("-start_at", "-pk")
    page = Paginator(events, 20).get_page(request.GET.get("page"))
    page.object_list = page.object_list.prefetch_related(Prefetch(
        "assignments",
        queryset=assignments.select_related("member__team", "function").order_by(
            "member__team__name", "function__name", "pk"),
        to_attr="personal_history",
    ))
    return page, form


@login_required
@never_cache
def agenda_list(request):
    can_create = teams_for(request.user, leaders_only=True).exists()
    if can_create and request.GET.get("modo") == "gerenciar":
        return redirect("painel:calendar_view")
    draft_count = managed_drafts(request.user).count() if can_create else 0
    history = request.GET.get("modo") == "historico"
    now = timezone.now()
    if history:
        page, history_form = personal_history(request, now)
        return render(request, "painel/agenda.html", {
            "events": page.object_list, "can_create": can_create,
            "management": False, "draft_count": draft_count, "history": True, "history_form": history_form,
            **pagination_context(request, page),
        })
    scoped_events = agenda_events_for(request.user).filter(
        end_at__gt=now,
    ).order_by("start_at", "pk")
    # Count and paginate the authorized event queryset before adding joins
    # for card statistics. Only fetch the data needed by the current page.
    page = Paginator(scoped_events, 20).get_page(request.GET.get("page"))
    events = (
        page.object_list.select_related("team").prefetch_related("additional_teams", "guest_teams")
        .annotate(
            total_assignments=Count("assignments", filter=Q(assignments__replaced_by__isnull=True)),
            confirmed_count=Count(
                "assignments",
                filter=Q(assignments__status=EventAssignment.Status.CONFIRMED),
            ),
        )
    )
    page.object_list = events
    return render(request, "painel/agenda.html", {
        "events": events,
        "can_create": can_create,
        "management": False,
        "draft_count": draft_count,
        **pagination_context(request, page),
    })


@login_required
@transaction.atomic
def event_form(request, pk=None):
    teams = teams_for(request.user, leaders_only=True)

    if not teams.exists():
        raise PermissionDenied

    event = None
    shared_edit = False

    if pk is not None:
        events = Event.objects.all()
        if request.method == "POST":
            events = events.select_for_update(of=("self",))
        event = get_object_or_404(
            events,
            Q(team__in=teams) | Q(pk__in=manageable_events_for(request.user).exclude(regular_key="").values("pk")),
            pk=pk,
            status=Event.Status.SCHEDULED,
        )
        shared_edit = not can_manage_team(request.user, event.team)
        if request.method == "POST" and event.regular_key:
            users = event.assignments.order_by().values("member__user_id")
            list(TeamMember.objects.filter(user_id__in=users).order_by("pk").select_for_update(of=("self",)))

    form = EventForm(
        request.POST if request.method == "POST" else None,
        instance=event,
        teams=teams, shared_edit=shared_edit,
    )

    if request.method == "POST" and form.is_valid():
        editing = event is not None
        changed = set(form.changed_data) & {
            "title", "event_type", "start_at", "end_at", "rehearsal_start_at", "is_communion", "location", "notes", "additional_teams",
        }
        event = form.save()
        if editing and "additional_teams" in changed:
            detached = event.guest_team_ids - {t.pk for t in event.participating_teams}
            if detached:
                event.guest_teams.remove(*detached)
        if editing and changed:
            notify_assigned(
                event, EventUpdateNotice.Kind.EVENT,
                "A programação foi alterada. Confira os dados atualizados do evento.",
            )
        return redirect(event_detail_url(event, month_mode(request)))

    mode = month_mode(request) if event else ""
    return render(request, "painel/event_form.html", {
        "form": form,
        "page_title": "Editar evento" if event else "Novo evento",
        "shared_edit": shared_edit,
        "month_mode": mode,
        "month_return_url": month_url(event, mode) if mode else "",
    })


@never_cache
@login_required
@transaction.atomic
def event_detail(request, pk):
    # GET: published events in the same church, plus existing authorized
    # management/history access. POST retains the original participant scope.
    if request.method == "POST":
        events = visible_events_for(request.user).select_related("team").select_for_update(of=("self",))
    else:
        events = readable_events_for(request.user).select_related("team__church").prefetch_related("additional_teams", "guest_teams")
    event = get_object_or_404(events, pk=pk)
    # The GET queryset already authorizes reading the event. This does not
    # grant any management rights; draft and foreign-church checks stay above.
    can_view_scale = True

    can_manage = (
        can_manage_team(request.user, event.team)
        and event.status == Event.Status.SCHEDULED
    )
    assignment_teams = managed_participants(request.user, event)
    can_manage_assignments = (
        event.status == Event.Status.SCHEDULED and assignment_teams.exists()
    )
    selected_assignment_team = None
    form_teams = assignment_teams
    if can_manage_assignments and request.GET.get("equipe"):
        try:
            team_pk = int(request.GET["equipe"])
        except (ValueError, OverflowError):
            return HttpResponseBadRequest("Equipe inválida.")
        if not 0 < team_pk <= 9223372036854775807:
            return HttpResponseBadRequest("Equipe inválida.")
        selected_assignment_team = get_object_or_404(assignment_teams, pk=team_pk)
        form_teams = assignment_teams.filter(pk=selected_assignment_team.pk)
    form = None
    if can_manage_assignments:
        if request.method == "POST":
            try:
                member_pk = int(request.POST.get("member", ""))
            except (ValueError, TypeError):
                member_pk = None
            if member_pk is not None and 0 < member_pk <= 9223372036854775807:
                list(TeamMember.objects.filter(pk=member_pk, team__in=form_teams)
                     .select_for_update(of=("self",)))
        form = AssignmentForm(
            request.POST if request.method == "POST" else None,
            event=event, teams=form_teams,
        )
        if request.method == "POST" and form.is_valid():
            assignment = form.save()
            cover_declines(event, [assignment])
            messages.success(request, "Integrante adicionado à escala.")
            return redirect(event_detail_url(event, month_mode(request), team=assignment.member.team_id,
                                             anchor="#adicionar-integrante"))
    elif request.method == "POST":
        raise PermissionDenied

    management_view = can_manage or can_manage_assignments
    assignments_qs = valid_assignments(event.assignments.all()).select_related(
        "member__user", "member__team", "function"
    ).order_by("function__name", "pk")
    if not management_view:
        # Show the current roster, not refusals, private notes or inactive links.
        assignments_qs = assignments_qs.filter(
            member__is_active=True, member__user__is_active=True,
            member__team__is_active=True,
        ).exclude(status=EventAssignment.Status.DECLINED).annotate(
            has_profile_photo=Exists(MemberProfilePhoto.objects.filter(
                user_id=OuterRef("member__user_id")
            ))
        )
    assignments = list(assignments_qs)
    coordination = None
    displayed_assignments = assignments
    if management_view and event.is_published:
        coordination = confirmation_panel(assignments, request.GET.get("situacao", "todos"))
        if coordination["selected_status"] is not None:
            displayed_assignments = [assignment for assignment in assignments
                                     if active_roster_entry(assignment)
                                     and assignment.status == coordination["selected_status"]]
    by_team = {}
    for assignment in displayed_assignments:
        assignment.role_icon = role_icon(assignment.function)
        if not management_view:
            # Never use a private username as the public display-name fallback.
            assignment.public_name = assignment.member.user.get_full_name().strip() or "Integrante"
        by_team.setdefault(assignment.member.team_id, []).append(assignment)
    managed_ids = set(assignment_teams.values_list("pk", flat=True)) if can_manage_assignments else set()
    # Keep existing assignments reviewable, including a previously opened
    # manual edit. Empty legacy worship cards do not belong on this EBD.
    keep = set(by_team) | event.guest_team_ids
    if selected_assignment_team:
        keep.add(selected_assignment_team.pk)
    groups = [{
        "team": team,
        "assignments": by_team.get(team.pk, []),
        "can_manage": team.pk in managed_ids,
    } for team in event.roster_teams(keep=keep) if management_view or team.is_active]
    guest_controls(request.user, event, groups, assignments)
    if event.is_published and event.start_at > timezone.now():
        choices = {}
        for group in groups:
            if not group["can_manage"] or group["is_guest"]:
                continue
            for slot in group["assignments"]:
                if slot.status != EventAssignment.Status.DECLINED or slot.replaced_by_id:
                    continue
                key = (group["team"].pk, slot.function_id)
                if key not in choices:
                    choices[key] = list(eligible_for_role(event, key[0], slot.function, slot.member.user_id))
                slot.show_vacancy = True
                slot.replacements = choices[key]
    # The assignment form belongs to the selected team card. Keep support for
    # older unscoped URLs and invalid legacy POSTs without rendering two forms.
    form_group_id = None
    if can_manage_assignments and form is not None:
        if selected_assignment_team is not None:
            form_group_id = selected_assignment_team.pk
        elif form.is_bound or request.GET.get("adicionar") == "1":
            form_group_id = next((group["team"].pk for group in groups if group["can_manage"]), None)
    for group in groups:
        group["show_add_form"] = group["can_manage"] and group["team"].pk == form_group_id

    mode = month_mode(request) if management_view else ""
    return render(request, "painel/event_detail.html", {
        "event": event,
        "month_mode": mode,
        "month_return_url": month_url(event, mode) if mode else "",
        "form_group_id": form_group_id,
        "groups": groups,
        "can_view_scale": can_view_scale,
        "form": form,
        "selected_assignment_team": selected_assignment_team,
        "show_assignment_form": request.GET.get("adicionar") == "1",
        "can_manage": can_manage,
        "can_edit_regular": bool(event.regular_key and can_manage_assignments),
        "can_manage_assignments": can_manage_assignments,
        "has_guest": any(g["is_guest"] for g in groups),
        "can_reuse_programming": can_reuse(event, any(g["can_manage"] and not g["is_guest"] for g in groups)),
        "can_suggest_roster": can_manage_assignments and event.start_at > timezone.now() and (not event.is_published or bool(event.regular_key)),
        "management_view": management_view,
        "roster_count": sum(not slot.replaced_by_id for slot in assignments),
        "coordination": coordination,
        "repertoire_items": list(event_items(event)) if not management_view else [],
    })


@login_required
@require_POST
@transaction.atomic
def assignment_remove(request, pk):
    manageable = manageable_events_for(request.user).filter(status=Event.Status.SCHEDULED)
    assignment = get_object_or_404(
        valid_assignments(EventAssignment.objects.filter(
            event__in=manageable,
            member__team__in=teams_for(request.user, leaders_only=True),
        )), pk=pk,
    )
    event = get_object_or_404(manageable.select_for_update(of=("self",)), pk=assignment.event_id)
    assignment = get_object_or_404(
        valid_assignments(EventAssignment.objects.filter(
            event=event, member__team__in=managed_participants(request.user, event),
        )).select_related("member__user", "member__team", "function").select_for_update(of=("self",)), pk=pk,
    )
    team_id = assignment.member.team_id
    remove_slot(event, assignment)

    mode = month_mode(request)
    # Preserve the open form only when the originating team was selected;
    # otherwise return directly to the card whose roster changed.
    if request.POST.get("open_team") == str(team_id):
        return redirect(event_detail_url(event, mode, team=team_id, anchor="#adicionar-integrante"))
    return redirect(event_detail_url(event, mode, anchor=f"#equipe-{team_id}"))


def my_assignments_for(user):
    return own_future_assignments(user)


@login_required
def my_assignments(request):
    assignments = my_assignments_for(request.user).select_related(
        "event__team", "member__team", "function"
    ).annotate(has_substitution=Exists(SubstitutionRequest.objects.filter(
        assignment_id=OuterRef("pk"), status=SubstitutionRequest.Status.PENDING,
    ))).order_by("event__start_at", "function__name")

    return render(request, "painel/my_assignments.html", {
        "assignments": assignments,
    })


@login_required
@require_POST
@transaction.atomic
def assignment_response(request, pk):
    status = request.POST.get("status")

    if status not in [
        EventAssignment.Status.CONFIRMED,
        EventAssignment.Status.DECLINED,
    ]:
        return HttpResponseBadRequest("Status inválido.")

    candidate = get_object_or_404(my_assignments_for(request.user), pk=pk)
    # Match the event-first lock order used by publication. Re-read the
    # assignment after acquiring the membership lock to reject transfers.
    get_object_or_404(Event.objects.select_for_update(of=("self",)), pk=candidate.event_id)
    get_object_or_404(TeamMember.objects.select_for_update(of=("self",)),
                      pk=candidate.member_id, user=request.user)
    assignment = get_object_or_404(
        my_assignments_for(request.user).select_for_update(of=("self",)),
        pk=pk,
    )

    if assignment.replaced_by_id:
        messages.info(request, "Outra pessoa já foi escalada para esta vaga.")
        return redirect("painel:my_assignments")
    if assignment.status == status:
        return redirect("painel:my_assignments")
    assignment.status = status

    try:
        assignment.full_clean()
        assignment.save(update_fields=["status"])
        if status == EventAssignment.Status.DECLINED:
            close_pending_for_assignment(assignment)
            leaders = TeamMember.objects.filter(
                team_id=assignment.member.team_id, access_level=TeamMember.AccessLevel.LEADER,
                is_active=True, removed_at__isnull=True, user__is_active=True,
            ).exclude(user_id=request.user.pk)
            EventUpdateNotice.objects.bulk_create([
                EventUpdateNotice(event_id=assignment.event_id, recipient_id=leader_id,
                    kind=EventUpdateNotice.Kind.DECLINED,
                    message=f"{assignment.member.team.name} · {assignment.function.name}. Confira a vaga na escala do evento.")
                for leader_id in leaders.values_list("user_id", flat=True)
            ])

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("painel:my_assignments")

    if status == EventAssignment.Status.CONFIRMED:
        messages.success(request, "Presença confirmada com sucesso!")
    else:
        messages.success(
            request,
            "Escala recusada. A liderança poderá preencher a vaga.",
        )

    return redirect("painel:my_assignments")
