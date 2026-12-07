from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q, F
from django.http import HttpResponseBadRequest
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST
from django.utils import timezone

from equipe.permissions import teams_for, can_manage_team
from escalas.models import Event, EventAssignment

from .agenda_forms import EventForm, AssignmentForm


@login_required
def agenda_list(request):

    teams = teams_for(request.user)

    events = Event.objects.filter(
        team__in=teams
    ).select_related("team").annotate(
        total_assignments=Count("assignments"),
        confirmed_count=Count(
            "assignments",
            filter=Q(
                assignments__status="CONFIRMED"
            )
        )
    ).order_by("start_at")

    return render(request, "painel/agenda.html", {
        "events": events,
        "can_create": teams_for(
            request.user,
            leaders_only=True
        ).exists(),
    })


@login_required
def event_form(request, pk=None):

    teams = teams_for(
        request.user,
        leaders_only=True
    )

    if not teams.exists():
        raise PermissionDenied

    event = None

    if pk is not None:
        event = get_object_or_404(
            Event,
            pk=pk,
            team__in=teams,
            status=Event.Status.SCHEDULED
        )

    form = EventForm(
        request.POST if request.method == "POST" else None,
        instance=event,
        teams=teams
    )

    if request.method == "POST" and form.is_valid():
        event = form.save()

        return redirect(
            "painel:event_detail",
            pk=event.pk
        )

    return render(request, "painel/event_form.html", {
        "form": form,
        "page_title": "Editar evento" if event else "Novo evento",
    })


@login_required
def event_detail(request, pk):

    event = get_object_or_404(
        Event,
        pk=pk,
        team__in=teams_for(request.user)
    )

    can_manage = (
        can_manage_team(request.user, event.team)
        and event.status == Event.Status.SCHEDULED
    )

    form = None

    if can_manage:

        form = AssignmentForm(
            request.POST if request.method == "POST" else None,
            event=event
        )

        if request.method == "POST" and form.is_valid():
            form.save()

            return redirect(
                "painel:event_detail",
                pk=event.pk
            )

    elif request.method == "POST":
        raise PermissionDenied

    assignments = event.assignments.select_related(
        "member__user",
        "function"
    ).order_by("function__name")

    return render(request, "painel/event_detail.html", {
        "event": event,
        "assignments": assignments,
        "form": form,
        "can_manage": can_manage,
    })


@login_required
@require_POST
def assignment_remove(request, pk):

    assignment = get_object_or_404(
        EventAssignment,
        pk=pk,
        event__team__in=teams_for(
            request.user,
            leaders_only=True
        ),
        event__status=Event.Status.SCHEDULED
    )

    event_id = assignment.event_id

    assignment.delete()

    return redirect(
        "painel:event_detail",
        pk=event_id
    )

def my_assignments_for(user):

    return EventAssignment.objects.filter(
        member__user=user,
        member__is_active=True,
        member__team_id=F("event__team_id"),
        event__team__in=teams_for(user),
        event__status=Event.Status.SCHEDULED,
        event__start_at__gt=timezone.now()
    )


@login_required
def my_assignments(request):

    assignments = my_assignments_for(
        request.user
    ).select_related(
        "event__team",
        "function"
    ).order_by("event__start_at", "function__name")

    return render(
        request,
        "painel/my_assignments.html",
        {"assignments": assignments}
    )


@login_required
@require_POST
@transaction.atomic
def assignment_response(request, pk):

    status = request.POST.get("status")

    if status not in [
        EventAssignment.Status.CONFIRMED,
        EventAssignment.Status.DECLINED
    ]:
        return HttpResponseBadRequest("Status inválido.")

    assignment = get_object_or_404(
        my_assignments_for(
            request.user
        ).select_for_update(of=("self",)),
        pk=pk
    )

    assignment.status = status

    try:
        assignment.full_clean()
        assignment.save(update_fields=["status"])

    except ValidationError as error:
        messages.error(
            request,
            " ".join(error.messages)
        )

        return redirect("painel:my_assignments")

    if status == EventAssignment.Status.CONFIRMED:
        messages.success(
            request,
            "Presença confirmada com sucesso!"
        )
    else:
        messages.success(
            request,
            "Sua indisponibilidade para esta função foi registrada."
        )

    return redirect("painel:my_assignments")