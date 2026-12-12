"""Delete unpublished drafts or cancel published events without losing history."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError, RestrictedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment, SubstitutionRequest
from escalas.publication import valid_assignments
from musicas.models import EventSong
from notificacoes.models import EventUpdateNotice
from .audit import audited_update
from .month_navigation import month_mode, month_url, event_detail_url


def available_operation(event):
    if event.status != Event.Status.SCHEDULED:
        return None
    if not event.is_published:
        return "delete"
    if event.end_at > timezone.now():
        return "cancel"
    return None


def managed_events(user):
    return Event.objects.filter(team__in=teams_for(user, leaders_only=True))


def notify_cancellation(event):
    recipients = (
        valid_assignments(EventAssignment.objects.filter(
            event=event,
            member__team__is_active=True,
            member__is_active=True,
            member__user__is_active=True,
        ))
        .order_by()
        .values_list("member__user_id", flat=True)
        .distinct()
    )
    # One notice per active recipient, even for multiple assignments.
    EventUpdateNotice.objects.bulk_create([
        EventUpdateNotice(
            recipient_id=user_id,
            event=event,
            kind=EventUpdateNotice.Kind.EVENT,
            message="Este evento foi cancelado. A escala não exige mais confirmação.",
        )
        for user_id in recipients
    ], batch_size=200)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def event_remove(request, pk):
    mode = month_mode(request)
    if request.method == "GET":
        event = get_object_or_404(managed_events(request.user).select_related("team"), pk=pk)
        operation = available_operation(event)
        if operation is None:
            messages.error(request, "Este evento já foi cancelado ou encerrado.")
            return redirect(event_detail_url(event, mode))
        return render(request, "painel/event_remove_confirm.html", {
            "event": event,
            "operation": operation,
            "month_mode": mode,
            "return_url": month_url(event, mode) if mode else event_detail_url(event),
        })

    with transaction.atomic():
        # The same event-first lock used by publication, assignment and repertoire views.
        event = get_object_or_404(managed_events(request.user).select_for_update(of=("self",)), pk=pk)
        operation = available_operation(event)
        if not operation or request.POST.get("operation") != operation:
            messages.error(request, "A situação do evento mudou. Confira os dados e tente novamente.")
            return redirect(event_detail_url(event, mode))

        if operation == "delete":
            # Protect historical data if an admin ever manually unpublished an event.
            if (
                EventUpdateNotice.objects.filter(event=event).exists()
                or SubstitutionRequest.objects.filter(event=event).exists()
                or EventAssignment.objects.filter(event=event, notice_read__isnull=False).exists()
                or EventAssignment.objects.filter(event=event).exclude(
                    status=EventAssignment.Status.PENDING
                ).exists()
            ):
                messages.error(request, "Este rascunho contém histórico de participação e não pode ser excluído por esta rotina.")
                return redirect(event_detail_url(event, mode))
            target = month_url(event, mode) if mode else reverse("painel:agenda_list") + "?modo=gerenciar"
            try:
                # A savepoint restores ALL draft rows if another protected dependency exists.
                with transaction.atomic():
                    EventSong.objects.filter(event=event).delete()
                    EventAssignment.objects.filter(event=event).delete()
                    event.delete()
            except (ProtectedError, RestrictedError, IntegrityError):
                messages.error(request, "Não foi possível excluir o rascunho. Existem registros vinculados que precisam ser preservados.")
                return redirect(event_detail_url(event, mode))
            messages.success(request, "Rascunho excluído. Integrantes e músicas da biblioteca foram preservados.")
            return redirect(target)

        event.status = Event.Status.CANCELLED
        event.save(update_fields=["status"])
        audited_update(SubstitutionRequest.objects.filter(event=event, status=SubstitutionRequest.Status.PENDING),
            status=SubstitutionRequest.Status.CANCELLED, resolved_at=timezone.now(),
        )
        notify_cancellation(event)
        messages.success(request, "Evento cancelado. Os integrantes escalados foram avisados na central de notificações.")
        return redirect(event_detail_url(event, mode))
