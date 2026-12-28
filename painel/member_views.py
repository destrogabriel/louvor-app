from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from .member_filters import render_member_list, member_return_query, redirect_member_list
from django.shortcuts import render, redirect, get_object_or_404

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for

from .member_forms import MemberForm
from .member_lifecycle_views import revoke_pending_member_invitations


@login_required
def member_list(request):

    search = request.GET.get("q", "").strip()[:100]

    managed_teams = teams_for(
        request.user,
        leaders_only=True
    )

    # Reuse the evaluated teams for the picker and permission check; joining
    # church here avoids an extra query for each team in its template.
    managed_teams = managed_teams.select_related("church__weekly_rotation").order_by("church__name", "name", "pk")
    managed_ids = [team.pk for team in managed_teams]
    request._louvor_can_manage = request.user.is_superuser or bool(managed_ids)

    if not request.user.is_superuser and not managed_ids:
        return redirect("painel:member_directory")

    members = TeamMember.objects.filter(team__in=managed_teams, removed_at__isnull=True)

    if search:
        members = members.filter(
            Q(user__username__icontains=search) |
            Q(user__first_name__icontains=search) |
            Q(user__last_name__icontains=search) |
            Q(team__name__icontains=search)
        )

    return render_member_list(request, "painel/members.html", {
        "members": members,
        "managed_teams": managed_teams,
        "managed_ids": managed_ids,
        "member_show_church": len({team.church_id for team in managed_teams}) > 1,
        "search": search,
    })


@login_required
@transaction.atomic
def member_form(request, team_id=None, pk=None):

    teams = teams_for(
        request.user,
        leaders_only=True
    )

    if not teams.exists():
        raise PermissionDenied

    member = None

    if pk is not None:

        member = get_object_or_404(
            TeamMember,
            pk=pk,
            team__in=teams,
            removed_at__isnull=True,
        )

        if request.method == "POST":
            get_object_or_404(Team.objects.select_for_update(of=("self",)),
                              pk=member.team_id, pk__in=teams.values("pk"))
            member = get_object_or_404(TeamMember.objects.select_for_update(of=("self",)),
                                       pk=pk, team__in=teams, removed_at__isnull=True)

        if (
            not request.user.is_superuser
            and member.access_level == TeamMember.AccessLevel.LEADER
        ):
            raise PermissionDenied

        team = member.team

    else:

        team = get_object_or_404(
            teams,
            pk=team_id
        )

    was_active = member is not None and member.is_active
    form = MemberForm(
        request.POST if request.method == "POST" else None,
        instance=member,
        team=team,
        actor=request.user
    )

    if request.method == "POST" and form.is_valid():

        try:
            with transaction.atomic():
                saved = form.save()
                if was_active and not saved.is_active:
                    revoke_pending_member_invitations(saved)

        except IntegrityError:
            form.add_error(
                None,
                "Não foi possível salvar o integrante. "
                "Verifique se ele já pertence à equipe."
            )

        else:
            return redirect_member_list(request)

    return render(request, "painel/member_form.html", {
        "form": form,
        "member_return_search": member_return_query(request),
        "team": team,
        "page_title": (
            "Editar integrante" if member
            else "Novo integrante"
        ),
    })