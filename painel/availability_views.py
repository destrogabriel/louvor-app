from collections import defaultdict
from datetime import datetime, time, timedelta
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from equipe.models import Unavailability
from escalas.models import Event, EventAssignment

from .availability_forms import AvailabilityForm, own_memberships


def overlaps_occurrences(start, end, days):
    return any(start <= day <= end for day in days)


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
        days = form.cleaned_data.get("occurrences")
        with transaction.atomic():
            member = get_object_or_404(
                memberships.select_for_update(of=("self",)),
                pk=form.cleaned_data["member"].pk,
            )
            # Inclusive dates. The event's end instant is exclusive.
            day_start = timezone.make_aware(
                datetime.combine(start, time.min), timezone.get_current_timezone(),
            )
            periods = member.unavailabilities.filter(start_date__lte=end, end_date__gte=start)
            assignments = EventAssignment.objects.filter(
                member=member, event__is_published=True,
                event__status=Event.Status.SCHEDULED,
                event__start_at__gt=timezone.now(),
                event__start_at__date__lte=end, event__end_at__gt=day_start,
            ).exclude(status=EventAssignment.Status.DECLINED)
            if days:
                overlaps = any(overlaps_occurrences(a, b, days) for a, b in periods.values_list("start_date", "end_date"))
                assigned = any(overlaps_occurrences(
                    timezone.localtime(a).date(),
                    timezone.localtime(b - timedelta(microseconds=1)).date(), days,
                ) for a, b in assignments.values_list("event__start_at", "event__end_at"))
            else:
                overlaps = periods.exists()
                assigned = assignments.exists()
            if overlaps:
                form.add_error(None, "Já existe uma indisponibilidade que coincide com esse período.")
            elif assigned:
                form.add_error(None, "Você já está escalado em uma das datas solicitadas. Acesse Minhas escalas e registre sua recusa antes de continuar.")
            else:
                if days:
                    series_id = uuid4()
                    Unavailability.objects.bulk_create([
                        Unavailability(member=member, start_date=day, end_date=day, series_id=series_id)
                        for day in days
                    ])
                    messages.success(request, f"Indisponibilidade recorrente registrada: {len(days)} data(s).")
                else:
                    member.unavailabilities.create(start_date=start, end_date=end)
                    messages.success(request, "Indisponibilidade registrada com sucesso!")
                return redirect("painel:availability_list")

    periods = Unavailability.objects.filter(
        member__in=memberships, end_date__gte=timezone.localdate(),
    ).select_related("member__team__church").order_by("start_date", "end_date", "pk")
    individual = []
    grouped = defaultdict(list)
    for period in periods:
        if period.series_id:
            grouped[(period.member_id, period.series_id)].append(period)
        else:
            individual.append(period)
    groups = [{"first": rows[0], "last": rows[-1], "rows": rows} for rows in grouped.values()]
    return render(request, "painel/availability.html", {
        "form": form, "periods": individual, "recurring_groups": groups,
        "has_membership": memberships.exists(),
    })


@login_required
@require_POST
@transaction.atomic
def availability_remove(request, pk):
    period = get_object_or_404(
        Unavailability, pk=pk, member__in=own_memberships(request.user),
        end_date__gte=timezone.localdate(),
    )
    member = get_object_or_404(own_memberships(request.user).select_for_update(of=("self",)), pk=period.member_id)
    period = get_object_or_404(Unavailability, pk=pk, member=member, end_date__gte=timezone.localdate())
    scope = request.POST.get("scope", "single")
    if scope == "series" and period.series_id:
        member.unavailabilities.filter(series_id=period.series_id, start_date__gte=timezone.localdate()).delete()
        messages.success(request, "Datas atuais e futuras desta recorrência removidas.")
    elif scope == "single":
        period.delete()
        messages.success(request, "Indisponibilidade removida com sucesso!")
    else:
        return HttpResponseBadRequest("Opção de remoção inválida.")
    return redirect("painel:availability_list")
