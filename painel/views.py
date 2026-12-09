from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.db.models import Q, Count, F, Exists, OuterRef
from django.core.exceptions import PermissionDenied

from equipe.models import Team
from equipe.permissions import teams_for, can_manage_team
from escalas.models import Event, EventAssignment
from escalas.publication import visible_events_for

from .forms import TeamForm


@login_required
def dashboard(request):

    teams = teams_for(request.user)
    now = timezone.now()

    # A agenda geral continua independente dos compromissos pessoais.
    own_assignments = EventAssignment.objects.filter(
        event_id=OuterRef("pk"),
        member__user=request.user,
        member__is_active=True,
        member__team_id=OuterRef("team_id"),
        status__in=(
            EventAssignment.Status.PENDING,
            EventAssignment.Status.CONFIRMED,
        ),
    )

    # EXISTS evita repetir um evento quando o integrante tem varias funcoes.
    events = visible_events_for(request.user).filter(
        start_at__gt=now,
        status=Event.Status.SCHEDULED,
        is_published=True,
    ).filter(Exists(own_assignments))

    stats = events.aggregate(
        total_events=Count(
            "pk",
            distinct=True
        ),
        pending=Count(
            "assignments",
            filter=Q(
                is_published=True,
                start_at__gt=now,
                assignments__member__user=request.user,
                assignments__member__is_active=True,
                assignments__member__team_id=F("team_id"),
                assignments__status=EventAssignment.Status.PENDING
            ),
            distinct=True
        )
    )

    upcoming_events = list(
        events.select_related("team")
        .order_by("start_at", "pk")[:5]
    )

    context = {
        "total_teams": teams.count(),
        "total_events": stats["total_events"],
        "pending": stats["pending"],
        "next_event": (
            upcoming_events[0]
            if upcoming_events
            else None
        ),
        "upcoming_events": upcoming_events,
    }

    return render(
        request,
        "painel/dashboard.html",
        context
    )


@login_required
def team_list(request):

    search = request.GET.get("q", "").strip()

    can_manage = (
        request.user.is_superuser
        and request.user.is_active
    )

    if can_manage:
        teams = Team.objects.all()
    else:
        teams = teams_for(request.user)

    if search:
        teams = teams.filter(
            Q(name__icontains=search) |
            Q(church__name__icontains=search)
        )

    teams = teams.select_related(
        "church"
    ).order_by("name")

    return render(request, "painel/teams.html", {
        "teams": teams,
        "search": search,
        "can_manage": can_manage,
    })


@login_required
def team_form(request, pk=None):

    if not request.user.is_superuser or not request.user.is_active:
        raise PermissionDenied

    team = None

    if pk is not None:
        team = get_object_or_404(Team, pk=pk)

    form = TeamForm(
        request.POST if request.method == "POST" else None,
        instance=team
    )

    if request.method == "POST" and form.is_valid():

        form.save()

        return redirect("painel:team_list")

    return render(request, "painel/team_form.html", {
        "form": form,
        "team": team,
        "page_title": "Editar equipe" if team else "Nova equipe",
    })
