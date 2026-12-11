from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from .member_filters import render_member_list
from django.shortcuts import render, redirect, get_object_or_404

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for

from .member_forms import MemberForm
from .member_lifecycle_views import revoke_pending_member_invitations


@login_required
def member_list(request):

    search = request.GET.get("q", "").strip()

    managed_teams = teams_for(
        request.user,
        leaders_only=True
    )

    managed_ids = list(
        managed_teams.values_list("id", flat=True)
    )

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

    members = members.select_related(
        "user", "team"
    ).prefetch_related(
        "functions"
    ).order_by("user__first_name", "user__username")

    return render_member_list(request, "painel/members.html", {
        "members": members,
        "managed_teams": managed_teams,
        "managed_ids": managed_ids,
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
            return redirect("painel:member_list")

    return render(request, "painel/member_form.html", {
        "form": form,
        "team": team,
        "page_title": (
            "Editar integrante" if member
            else "Novo integrante"
        ),
    })