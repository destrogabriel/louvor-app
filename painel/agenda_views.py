from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from equipe.models import TeamMember
from equipe.permissions import can_manage_team, teams_for
from escalas.models import Event, EventAssignment
from escalas.publication import visible_events_for
from notificacoes.models import EventUpdateNotice
from notificacoes.services import notify_assigned, notify_removal

from .agenda_forms import AssignmentForm, EventForm


@login_required
def agenda_list(request):
    events = (
        visible_events_for(request.user)
        .select_related("team")
        .annotate(
            total_assignments=Count("assignments"),
            confirmed_count=Count(
                "assignments",
                filter=Q(assignments__status=EventAssignment.Status.CONFIRMED),
            ),
        )
        .order_by("start_at")
    )

    events = events.exclude(
        status=Event.Status.CANCELLED
    )
    return render(request, "painel/agenda.html", {
        "events": events,
        "can_create": teams_for(request.user, leaders_only=True).exists(),
    })


@login_required
@transaction.atomic
def event_form(request, pk=None):
    teams = teams_for(request.user, leaders_only=True)

    if not teams.exists():
        raise PermissionDenied

    event = None

    if pk is not None:
        events = Event.objects.all()
        if request.method == "POST":
            events = events.select_for_update(of=("self",))
        event = get_object_or_404(
            events,
            pk=pk,
            team__in=teams,
            status=Event.Status.SCHEDULED,
        )

    form = EventForm(
        request.POST if request.method == "POST" else None,
        instance=event,
        teams=teams,
    )

    if request.method == "POST" and form.is_valid():
        editing = event is not None
        changed = set(form.changed_data) & {
            "title", "event_type", "start_at", "end_at", "location", "notes",
        }
        event = form.save()
        if editing and changed:
            notify_assigned(
                event, EventUpdateNotice.Kind.EVENT,
                "A programação foi alterada. Confira os dados atualizados do evento.",
            )
        return redirect("painel:event_detail", pk=event.pk)

    return render(request, "painel/event_form.html", {
        "form": form,
        "page_title": "Editar evento" if event else "Novo evento",
    })


@login_required
@transaction.atomic
def event_detail(request, pk):
    events = visible_events_for(request.user).select_related("team")
    if request.method == "POST":
        events = events.select_for_update(of=("self",))
    event = get_object_or_404(events, pk=pk)

    can_manage = (
        can_manage_team(request.user, event.team)
        and event.status == Event.Status.SCHEDULED
    )

    form = None

    if can_manage:
        if request.method == "POST":
            # Lock the selected member before the form reads its active state.
            try:
                member_pk = int(request.POST.get("member", ""))
            except (ValueError, TypeError):
                member_pk = None
            if member_pk is not None and 0 < member_pk <= 9223372036854775807:
                list(TeamMember.objects.filter(pk=member_pk, team_id=event.team_id)
                     .select_for_update(of=("self",)))
        form = AssignmentForm(
            request.POST if request.method == "POST" else None,
            event=event,
        )

        if request.method == "POST" and form.is_valid():
            form.save()
            return redirect("painel:event_detail", pk=event.pk)

    elif request.method == "POST":
        raise PermissionDenied

    assignments = event.assignments.select_related(
        "member__user", "function"
    ).order_by("function__name")

    return render(request, "painel/event_detail.html", {
        "event": event,
        "assignments": assignments,
        "form": form,
        "can_manage": can_manage,
    })


@login_required
@require_POST
@transaction.atomic
def assignment_remove(request, pk):
    manageable = Event.objects.filter(
        team__in=teams_for(request.user, leaders_only=True),
        status=Event.Status.SCHEDULED,
    )
    assignment = get_object_or_404(
        EventAssignment.objects.filter(event__in=manageable), pk=pk,
    )
    # Lock event first, as in publication and repertoire changes.
    event = get_object_or_404(manageable.select_for_update(of=("self",)), pk=assignment.event_id)
    assignment = get_object_or_404(
        EventAssignment.objects.filter(event=event).select_related(
            "member__user", "function"
        ).select_for_update(of=("self",)), pk=pk,
    )
    event_id = event.pk
    notify_removal(event, assignment)
    assignment.delete()

    return redirect("painel:event_detail", pk=event_id)


def my_assignments_for(user):
    return EventAssignment.objects.filter(
        member__user=user,
        member__is_active=True,
        member__team_id=F("event__team_id"),
        event__team__in=teams_for(user),
        event__status=Event.Status.SCHEDULED,
        event__is_published=True,
        event__start_at__gt=timezone.now(),
    )


@login_required
def my_assignments(request):
    assignments = my_assignments_for(request.user).select_related(
        "event__team", "function"
    ).order_by("event__start_at", "function__name")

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

    assignment.status = status

    try:
        assignment.full_clean()
        assignment.save(update_fields=["status"])

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("painel:my_assignments")

    if status == EventAssignment.Status.CONFIRMED:
        messages.success(request, "Presença confirmada com sucesso!")
    else:
        messages.success(
            request,
            "Sua indisponibilidade para esta função foi registrada.",
        )

    return redirect("painel:my_assignments")
