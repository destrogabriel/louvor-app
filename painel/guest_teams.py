"""Event-specific guests. Marking a team never deletes any assignment."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from escalas.models import Event, EventAssignment
from escalas.publication import manageable_events_for, managed_participants, valid_assignments
from escalas.substitutions import close_pending_for_assignment
from notificacoes.services import notify_removal
from .month_navigation import event_detail_url, month_mode

REMOVAL_SALT = "louvor.guest-removal.v1"
REMOVABLE = (EventAssignment.Status.CONFIRMED, EventAssignment.Status.PENDING)


def removal_snapshot(user, event, team_id, marker, slots):
    return {
        "user": user.pk, "event": event.pk, "team": team_id, "marker": marker,
        "published": event.is_published, "start": event.start_at.isoformat(),
        "slots": sorted([a.pk, a.member_id, a.member.user_id, a.function_id, a.status] for a in slots),
    }


def guest_controls(user, event, groups, assignments):
    """Review the full team even when the confirmation panel has a status filter."""
    guests = event.guest_team_ids
    upcoming = event.status == Event.Status.SCHEDULED and event.start_at > timezone.now()
    markers = {}
    if guests and upcoming and assignments and any(g["can_manage"] for g in groups):
        markers = dict(event.guest_teams.through.objects.filter(event_id=event.pk).values_list("team_id", "pk"))
    for group in groups:
        team = group["team"]
        pk = team.pk
        group["is_guest"] = pk in guests
        group["can_set_guest"] = group["can_manage"] and upcoming
        # Keep the actual team next to the switch that changes its status.
        show_guest = group["is_guest"] and not group["can_set_guest"]
        group["display_name"] = event.guest_team_label(team) if show_guest else team.name
        if pk not in markers or not group["can_set_guest"]:
            continue
        slots = [a for a in assignments if a.member.team_id == pk and a.status in REMOVABLE]
        if slots:
            group["guest_slots"] = slots
            group["guest_token"] = signing.dumps(
                removal_snapshot(user, event, pk, markers[pk], slots), salt=REMOVAL_SALT, compress=True,
            )


def remove_slot(event, assignment):
    notify_removal(event, assignment)
    close_pending_for_assignment(assignment)
    assignment.delete()


@login_required
@require_POST
@transaction.atomic
def event_guest_team(request, pk, team_id):
    event = get_object_or_404(
        manageable_events_for(request.user).filter(
            status=Event.Status.SCHEDULED, start_at__gt=timezone.now(),
        ).select_for_update(of=("self",)), pk=pk,
    )
    team = get_object_or_404(managed_participants(request.user, event), pk=team_id)
    target = event_detail_url(event, month_mode(request), anchor=f"#equipe-{team.pk}")
    action = request.POST.get("action")
    if action == "mark":
        event.guest_teams.add(team)
    elif action == "unmark":
        event.guest_teams.remove(team)
        messages.success(request, f"{team.name} voltou a receber sugestões neste evento.")
    elif action == "remove":
        try:
            approved = signing.loads(request.POST.get("token", ""), salt=REMOVAL_SALT, max_age=1800)
        except signing.BadSignature:
            messages.error(request, "A confirmação expirou ou é inválida. Confira os nomes novamente.")
            return redirect(target)
        marker = event.guest_teams.through.objects.filter(
            event_id=event.pk, team_id=team.pk,
        ).values_list("pk", flat=True).first()
        slots = list(valid_assignments(event.assignments.filter(
            member__team=team, status__in=REMOVABLE,
        )).select_related("member__user", "member__team", "function").order_by("pk")
            .select_for_update(of=("self",)))
        if not marker or not slots or approved != removal_snapshot(request.user, event, team.pk, marker, slots):
            messages.error(request, "A escala mudou. Confira a lista novamente. Nenhum nome foi removido.")
            return redirect(target)
        for slot in slots:
            remove_slot(event, slot)
        messages.success(request, f"Escalações removidas de {team.name} neste evento.")
    else:
        return HttpResponseBadRequest("Ação inválida.")
    return redirect(target)
