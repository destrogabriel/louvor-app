from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.db.models import Count, Q, Exists, OuterRef
from django.core.exceptions import PermissionDenied

from equipe.models import Team
from usuarios.models import MemberContact
from equipe.permissions import teams_for, can_manage_team
from escalas.models import Event, EventAssignment
from escalas.publication import visible_events_for, own_future_assignments

from .forms import TeamForm
from notificacoes.announcements import announcement_teams, visible_announcements, with_read_state
from notificacoes.push_config import push_enabled


@login_required
def dashboard(request):

    teams = teams_for(request.user)
    now = timezone.now()

    # Compromissos pessoais e próximo culto da igreja são consultas distintas.
    own_assignments = own_future_assignments(request.user)
    relevant = own_assignments.exclude(status=EventAssignment.Status.DECLINED)
    visible_upcoming = visible_events_for(request.user).filter(
        start_at__gt=now, status=Event.Status.SCHEDULED, is_published=True,
    )
    events = visible_upcoming.filter(Exists(relevant.filter(event_id=OuterRef("pk"))))
    # The own-assignment scope already enforces active team membership,
    # same-church participation, published/scheduled events and future dates.
    # Count distinct events and pending assignments in one aggregate.
    stats = own_assignments.aggregate(
        total_events=Count(
            "event_id", distinct=True,
            filter=~Q(status=EventAssignment.Status.DECLINED),
        ),
        pending=Count("pk", filter=Q(status=EventAssignment.Status.PENDING)),
    )

    upcoming_events = list(
        events.select_related("team").prefetch_related("additional_teams", "guest_teams")
        .order_by("start_at", "pk")[:3]
    )

    # Exibe o próximo culto publicado da igreja, mesmo sem escala pessoal.
    # Não expõe eventos de igrejas sem acesso nem rascunhos.
    next_event = (
        Event.objects.filter(
            team__church_id__in=teams.values("church_id"),
            team__church__is_active=True,
            event_type=Event.EventType.SERVICE,
            status=Event.Status.SCHEDULED,
            is_published=True,
            start_at__gt=now,
        ).select_related("team__church").prefetch_related("additional_teams", "guest_teams")
        .order_by("start_at", "pk").first()
    )

    context = {
        "total_teams": teams.count(),
        "push_available": push_enabled(),
        "can_publish_announcements": announcement_teams(request.user, leaders_only=True).exists(),
        "dashboard_announcements": with_read_state(visible_announcements(request.user), request.user)
            .select_related("church", "team")[:1],
        "show_whatsapp_reminder": not request.user.is_superuser and not MemberContact.objects.filter(user=request.user).exists(),
        "total_events": stats["total_events"],
        "pending": stats["pending"],
        "next_event": next_event,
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
        teams = teams_for(request.user, leaders_only=True)
        if not teams.exists():
            return redirect("painel:member_directory")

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
