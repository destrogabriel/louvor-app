from datetime import datetime, time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from equipe.models import Unavailability
from escalas.models import Event, EventAssignment

from .availability_forms import AvailabilityForm, own_memberships


@login_required
@require_http_methods(["GET", "POST"])
def availability_list(request):
    memberships = own_memberships(request.user)
    form = AvailabilityForm(
        request.POST if request.method == "POST" else None,
        user=request.user,
    )

    if request.method == "POST" and form.is_valid():
        start = form.cleaned_data["start_date"]
        end = form.cleaned_data["end_date"]
        with transaction.atomic():
            member = get_object_or_404(
                memberships.select_for_update(of=("self",)),
                pk=form.cleaned_data["member"].pk,
            )
            # Inclusive dates. The event's end instant is exclusive.
            day_start = timezone.make_aware(
                datetime.combine(start, time.min),
                timezone.get_current_timezone(),
            )
            overlaps = member.unavailabilities.filter(
                start_date__lte=end,
                end_date__gte=start,
            ).exists()
            assignments = EventAssignment.objects.filter(
                member=member,
                event__is_published=True,
                event__status=Event.Status.SCHEDULED,
                event__start_at__gt=timezone.now(),
                event__start_at__date__lte=end,
                event__end_at__gt=day_start,
            ).exclude(status=EventAssignment.Status.DECLINED)

            if overlaps:
                form.add_error(None, "Já existe uma indisponibilidade que coincide com esse período.")
            elif assignments.exists():
                form.add_error(None, "Você já está escalado neste período. Acesse Minhas escalas e registre sua recusa antes de continuar.")
            else:
                member.unavailabilities.create(start_date=start, end_date=end)
                messages.success(request, "Indisponibilidade registrada com sucesso!")
                return redirect("painel:availability_list")

    periods = Unavailability.objects.filter(
        member__in=memberships,
        end_date__gte=timezone.localdate(),
    ).select_related("member__team__church").order_by("start_date", "end_date", "pk")

    return render(request, "painel/availability.html", {
        "form": form,
        "periods": periods,
        "has_membership": memberships.exists(),
    })


@login_required
@require_POST
def availability_remove(request, pk):
    period = get_object_or_404(
        Unavailability,
        pk=pk,
        member__in=own_memberships(request.user),
        end_date__gte=timezone.localdate(),
    )
    period.delete()
    messages.success(request, "Indisponibilidade removida com sucesso!")
    return redirect("painel:availability_list")
