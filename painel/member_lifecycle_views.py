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
from escalas.models import EventAssignment
from usuarios.models import TeamInvitation
from .member_transfer_views import has_open_assignments


def removable_memberships(actor):
    # Leadership changes and global account management remain administrative.
    return TeamMember.objects.filter(
        team__in=teams_for(actor, leaders_only=True),
        access_level=TeamMember.AccessLevel.MEMBER,
        user__is_superuser=False,
        user__is_staff=False,
    ).exclude(user_id=actor.pk)


def revoke_pending_member_invitations(member):
    """Called inside the team-locked transaction before deactivation/deletion."""
    if member.user.email:
        now = timezone.now()
        TeamInvitation.objects.filter(
            team_id=member.team_id, email__iexact=member.user.email,
            accepted_at__isnull=True, revoked_at__isnull=True,
            expires_at__gt=now,
        ).update(revoked_at=now)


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
        try:
            with transaction.atomic():
                # Same team-first lock used for invitation issuance/acceptance.
                team = get_object_or_404(
                    Team.objects.select_for_update(of=("self",)),
                    pk=member.team_id,
                    pk__in=teams_for(request.user, leaders_only=True).values("pk"),
                )
                # Acquire the membership lock before checking assignments.
                member = get_object_or_404(
                    removable_memberships(request.user).select_related("user", "team__church")
                    .select_for_update(of=("self",)), pk=pk, team=team,
                )
                if has_open_assignments(member):
                    return render_confirmation(request, member,
                        "Existem escalações pendentes ou confirmadas em eventos futuros ou em andamento. Resolva essas escalações antes de remover o integrante.")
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
                    member.save(update_fields=["is_active"])
        except IntegrityError:
            # All changes, including invitation revocations, roll back together.
            member = get_object_or_404(removable_memberships(request.user), pk=pk)
            return render_confirmation(request, member,
                "Não foi possível remover o integrante. Atualize a página e tente novamente.")
        if historical:
            messages.success(request, "Integrante inativado nesta equipe. O histórico foi preservado. Você pode enviar um novo convite para o mesmo e-mail.")
        else:
            messages.success(request, "Vínculo excluído com sucesso. Você pode enviar um novo convite para o mesmo e-mail.")
        return redirect("painel:member_list")
    return render_confirmation(request, member)


def render_confirmation(request, member, error=""):
    return render(request, "painel/member_remove_confirm.html", {
        "member": member,
        "has_history": has_history(member),
        "has_open_assignments": has_open_assignments(member),
        "error": error,
    })
