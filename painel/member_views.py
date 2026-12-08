from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from .member_filters import render_member_list
from django.shortcuts import render, redirect, get_object_or_404

from equipe.models import Team, TeamMember
from equipe.permissions import teams_for

from .member_forms import MemberForm


@login_required
def member_list(request):

    search = request.GET.get("q", "").strip()

    teams = teams_for(request.user)

    managed_teams = teams_for(
        request.user,
        leaders_only=True
    )

    managed_ids = list(
        managed_teams.values_list("id", flat=True)
    )

    members = TeamMember.objects.filter(
        team__in=teams
    )

    members = members.filter(
        Q(team_id__in=managed_ids) |
        Q(is_active=True, user__is_active=True)
    )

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
            team__in=teams
        )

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

    form = MemberForm(
        request.POST if request.method == "POST" else None,
        instance=member,
        team=team,
        actor=request.user
    )

    if request.method == "POST" and form.is_valid():

        try:
            with transaction.atomic():
                form.save()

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