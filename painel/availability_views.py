from collections import defaultdict
from datetime import datetime, time
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from equipe.availability import shift_dates
from equipe.models import Unavailability
from escalas.models import Event, EventAssignment

from .availability_forms import AvailabilityForm, own_memberships


def selected_dates_overlap(start, end, days, span):
    if not span:
        return False
    first, last = span
    if days:
        return any(first <= day <= last for day in days)
    return first <= end and last >= start


def save_periods(memberships, data):
    """Lock all selected memberships in order. Any conflict cancels the entire request."""
    start, end = data["start_date"], data["end_date"]
    days, shift = data.get("occurrences"), data["shift"]
    full = Unavailability.Shift.FULL
    with transaction.atomic():
        links = list(memberships.filter(pk__in=data["member_ids"]).order_by("pk")
                     .select_for_update(of=("self",)).values_list("pk", flat=True))
        if not links or len(links) != len(data["member_ids"]):
            return "Seus vínculos mudaram. Confira as equipes e tente novamente."
        existing = Unavailability.objects.filter(
            member_id__in=links, start_date__lte=end, end_date__gte=start,
        )
        if shift != full:
            existing = existing.filter(shift__in=(shift, full))
        if any(selected_dates_overlap(start, end, days, span)
               for span in existing.values_list("start_date", "end_date")):
            return "Já existe uma indisponibilidade nesse turno para uma das equipes selecionadas."
        assignments = EventAssignment.objects.filter(
            member_id__in=links, event__is_published=True, event__status=Event.Status.SCHEDULED,
            event__start_at__gt=timezone.now(), event__start_at__date__lte=end,
            event__end_at__gt=timezone.make_aware(datetime.combine(start, time.min)),
        ).exclude(status=EventAssignment.Status.DECLINED)
        events = Event.objects.filter(pk__in=assignments.values("event_id")).only(
            "start_at", "end_at", "rehearsal_start_at", "event_type", "regular_key", "title", "is_communion"
        )
        for event in events:
            if selected_dates_overlap(start, end, days, shift_dates(event.arrival_at, event.end_at, shift)):
                return "Você já está escalado nesse horário. Registre a recusa em Minhas escalas antes de continuar."
        spans = [(day, day) for day in days] if days else [(start, end)]
        rows = []
        for member_id in links:
            series = uuid4() if days else None
            rows.extend(Unavailability(member_id=member_id, start_date=a, end_date=b,
                                       series_id=series, shift=shift, team_only=True) for a, b in spans)
        Unavailability.objects.bulk_create(rows, batch_size=100)


@login_required
@require_http_methods(["GET", "POST"])
def availability_list(request):
    memberships = own_memberships(request.user)
    form = AvailabilityForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        error = save_periods(memberships, form.cleaned_data)
        if error:
            form.add_error(None, error)
        else:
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
    entries = sorted(groups + [{"first": item} for item in individual],
                     key=lambda g: (g["first"].start_date, g["first"].pk))
    return render(request, "painel/availability.html", {
        "form": form, "periods": individual, "recurring_groups": groups,
        "entries": entries, "has_membership": bool(form.memberships),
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
