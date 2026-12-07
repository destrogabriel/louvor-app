from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.utils import timezone

from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment


@login_required
def dashboard(request):

    teams = teams_for(request.user)

    events = Event.objects.filter(
        team__in=teams,
        start_at__gte=timezone.now(),
        status=Event.Status.SCHEDULED
    ).select_related("team").order_by("start_at")

    pending = EventAssignment.objects.filter(
        event__in=events,
        member__user=request.user,
        member__is_active=True,
        status=EventAssignment.Status.PENDING
    ).count()

    context = {
        "total_teams": teams.count(),
        "total_events": events.count(),
        "pending": pending,
        "next_event": events.first(),
        "upcoming_events": events[:5],
    }

    return render(
        request,
        "painel/dashboard.html",
        context
    )