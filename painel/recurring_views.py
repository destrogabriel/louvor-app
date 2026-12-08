from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from equipe.models import Team
from equipe.permissions import teams_for
from escalas.models import Event

from .recurring_forms import RecurringEventForm


def duplicates(team, title, schedule):
    return Event.objects.filter(
        team=team,
        title__iexact=title,
        start_at__in=[start for start, _ in schedule],
        status=Event.Status.SCHEDULED,
    ).order_by("start_at")


def ensure_no_duplicates(team, title, schedule):
    existing = list(duplicates(team, title, schedule).values_list("start_at", flat=True))
    if existing:
        dates = ", ".join(timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") for dt in existing)
        raise ValidationError("Já existe programação com esse título nestes horários: " + dates + ". Nenhum evento foi criado.")


@login_required
@require_http_methods(["GET", "POST"])
def recurring_event_create(request):
    teams = teams_for(request.user, leaders_only=True)
    if not teams.exists():
        raise PermissionDenied

    form = RecurringEventForm(
        request.POST if request.method == "POST" else None,
        teams=teams,
    )
    schedule = []
    if request.method == "POST":
        action = request.POST.get("action")
        if action not in ("preview", "create"):
            return HttpResponseBadRequest("Ação inválida.")
        if form.is_valid():
            prototype = form.save(commit=False)
            schedule = form.schedule
            try:
                if action == "preview":
                    ensure_no_duplicates(prototype.team, prototype.title, schedule)
                else:
                    with transaction.atomic():
                        # Serialize recurring creations for the same team.
                        team = Team.objects.select_for_update().filter(
                            pk=prototype.team_id
                        ).first()
                        if team is None or not teams_for(
                            request.user, leaders_only=True
                        ).filter(pk=team.pk).exists():
                            raise PermissionDenied
                        if schedule[0][0] <= timezone.now():
                            raise ValidationError("O primeiro evento deve ocorrer no futuro.")
                        ensure_no_duplicates(team, prototype.title, schedule)
                        for start, end in schedule:
                            event = Event(
                                team=team,
                                title=prototype.title,
                                event_type=prototype.event_type,
                                start_at=start,
                                end_at=end,
                                location=prototype.location,
                                notes=prototype.notes,
                                status=Event.Status.SCHEDULED,
                                is_published=False,
                            )
                            event.full_clean()
                            event.save()
                    messages.success(
                        request,
                        f"{len(schedule)} eventos criados como rascunho. "
                        "Monte as escalas e os repertórios antes de publicar.",
                    )
                    return redirect("painel:agenda_list")
            except ValidationError as exc:
                form.add_error(None, " ".join(exc.messages))
                schedule = []

    return render(request, "painel/recurring_event_form.html", {
        "form": form,
        "schedule": schedule,
    })
