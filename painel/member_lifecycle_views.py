"""Remove only the authorized membership; keep the person's account and history."""
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction, IntegrityError
from django.db.models.deletion import ProtectedError, RestrictedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment, SubstitutionRequest
from escalas.publication import valid_assignments
from notificacoes.services import notify_removal
from usuarios.models import TeamInvitation
from .member_transfer_views import open_assignments
from .audit import audited_update
from .member_filters import member_return_query, redirect_member_list


def removable_memberships(actor):
    # Leadership changes and global account management remain administrative.
    return TeamMember.objects.filter(
        team__in=teams_for(actor, leaders_only=True),
        access_level=TeamMember.AccessLevel.MEMBER,
        user__is_superuser=False,
        user__is_staff=False,
        removed_at__isnull=True,
    ).exclude(user_id=actor.pk)


def revoke_pending_member_invitations(member):
    """Called inside the team-locked transaction before deactivation/deletion."""
    if member.user.email:
        now = timezone.now()
        audited_update(TeamInvitation.objects.filter(
            team_id=member.team_id, email__iexact=member.user.email,
            accepted_at__isnull=True, revoked_at__isnull=True,
            expires_at__gt=now,
        ), revoked_at=now)


def has_history(member):
    return (EventAssignment.objects.filter(member=member).exists()
            or member.unavailabilities.exists())


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def member_remove(request, pk):
    member = get_object_or_404(
        removable_memberships(request.user).select_related("user", "team__church"),
        pk=pk,
    )
    if request.method == "POST":
        if request.POST.get("confirm") != "yes":
            return render_confirmation(request, member, "Confirme a remoção do integrante.")
        removed_count = 0
        try:
            with transaction.atomic():
                # Agenda writes lock event first, then membership. Lock all the
                # affected events in the same order, before the team/member locks.
                event_ids = set(open_assignments(member).values_list("event_id", flat=True))
                locked_events = set(Event.objects.filter(pk__in=event_ids)
                    .order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
                # Same team-first lock used for invitation issuance/acceptance.
                team = get_object_or_404(
                    Team.objects.select_for_update(of=("self",)),
                    pk=member.team_id,
                    pk__in=teams_for(request.user, leaders_only=True).values("pk"),
                )
                member = get_object_or_404(
                    removable_memberships(request.user).select_related("user", "team__church")
                    .select_for_update(of=("self",)), pk=pk, team=team,
                )
                assignments = list(open_assignments(member).select_related(
                    "event", "member__user", "member__team", "function"
                ).order_by("pk").select_for_update(of=("self",)))
                if assignments:
                    if not request.user.is_superuser or request.POST.get("force_remove") != "yes":
                        return render_confirmation(request, member,
                            "Existem escalações pendentes ou confirmadas em eventos futuros ou em andamento. A remoção forçada exige confirmação do administrador.")
                    if any(item.event_id not in locked_events for item in assignments):
                        return render_confirmation(request, member,
                            "As escalações mudaram durante a operação. Revise a lista e confirme novamente.")
                    # Only remove the current membership's open assignments.
                    # Other team memberships, cancelled/declined and past records remain intact.
                    for assignment in assignments:
                        notify_removal(assignment.event, assignment)
                    removed_count = len(assignments)
                    assignment_ids = [item.pk for item in assignments]
                    audited_update(SubstitutionRequest.objects.filter(assignment_id__in=assignment_ids,
                        status=SubstitutionRequest.Status.PENDING),
                        status=SubstitutionRequest.Status.CANCELLED, resolved_at=timezone.now())
                    EventAssignment.objects.filter(pk__in=assignment_ids).delete()
                revoke_pending_member_invitations(member)
                historical = has_history(member)
                if not historical:
                    try:
                        with transaction.atomic():
                            member.delete()
                    except (ProtectedError, RestrictedError):
                        # Preserve other dependencies even if introduced later.
                        historical = True
                if historical:
                    member.is_active = False
                    member.removed_at = timezone.now()
                    member.save(update_fields=["is_active", "removed_at"])
        except (IntegrityError, ProtectedError, RestrictedError):
            # All changes, including assignment removal and invitations, roll back together.
            member = get_object_or_404(removable_memberships(request.user), pk=pk)
            return render_confirmation(request, member,
                "Não foi possível remover o integrante. Atualize a página e tente novamente.")
        if historical:
            message = "Integrante removido desta equipe. O histórico foi preservado. Você pode enviar um novo convite para o mesmo e-mail."
        else:
            message = "Vínculo excluído com sucesso. Você pode enviar um novo convite para o mesmo e-mail."
        if removed_count:
            message += f" Escalações em aberto removidas: {removed_count}."
        messages.success(request, message)
        return redirect_member_list(request)
    return render_confirmation(request, member)


def render_confirmation(request, member, error=""):
    assignments = open_assignments(member).select_related("event", "function").order_by("event__start_at", "pk")
    count = assignments.count()
    # Invalid legacy links may point to another church. Never reveal their
    # event details to leaders; the administrator can resolve those links.
    if not request.user.is_superuser:
        assignments = valid_assignments(assignments)
    return render(request, "painel/member_remove_confirm.html", {
        "member": member,
        "member_return_search": member_return_query(request),
        "has_history": has_history(member),
        "has_open_assignments": count > 0,
        "open_count": count,
        "open_items": list(assignments[:25]),
        "can_force_remove": request.user.is_superuser,
        "error": error,
    })
