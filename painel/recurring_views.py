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
from escalas.publication import events_for_teams

from .recurring_forms import RecurringEventForm
from .rotation_views import require_admin


def duplicates(teams, title, schedule):
    return events_for_teams(teams).filter(
        title__iexact=title,
        start_at__in=[start for start, _ in schedule],
        status=Event.Status.SCHEDULED,
    ).order_by("start_at")


def ensure_no_duplicates(teams, title, schedule):
    existing = list(duplicates(teams, title, schedule).values_list("start_at", flat=True))
    if existing:
        dates = ", ".join(timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") for dt in existing)
        raise ValidationError("Já existe programação com esse título nestes horários: " + dates + ". Nenhum evento foi criado.")


@login_required
@require_http_methods(["GET", "POST"])
def recurring_event_create(request):
    require_admin(request.user)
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
            extra_ids = list(form.cleaned_data["additional_teams"].values_list("pk", flat=True))
            participating = Team.objects.filter(pk__in=[prototype.team_id, *extra_ids])
            try:
                if action == "preview":
                    ensure_no_duplicates(participating, prototype.title, schedule)
                else:
                    with transaction.atomic():
                        # Stable order prevents deadlocks among recurring creations.
                        locked = list(participating.select_for_update().order_by("pk"))
                        team = next((t for t in locked if t.pk == prototype.team_id), None)
                        if len(locked) != 1 + len(extra_ids) or any(
                            not t.is_active or t.church_id != prototype.team.church_id for t in locked
                        ):
                            raise ValidationError("Uma das equipes selecionadas não está disponível.")
                        if team is None or not teams_for(
                            request.user, leaders_only=True
                        ).filter(pk=team.pk).exists():
                            raise PermissionDenied
                        if schedule[0][0] <= timezone.now():
                            raise ValidationError("O primeiro evento deve ocorrer no futuro.")
                        ensure_no_duplicates(participating, prototype.title, schedule)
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
                            event.additional_teams.set(extra_ids)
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
