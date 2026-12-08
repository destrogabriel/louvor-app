"""Internal notifications. Call inside the transaction that changes the event."""
from django.utils import timezone

from escalas.models import Event, EventAssignment
from .models import EventUpdateNotice


def can_notify(event):
    return (
        event.is_published
        and event.status == Event.Status.SCHEDULED
        and event.start_at > timezone.now()
    )


def notify_assigned(event, kind, message):
    if not can_notify(event):
        return
    recipients = EventAssignment.objects.filter(
        event=event,
        member__team_id=event.team_id,
        member__is_active=True,
        member__user__is_active=True,
    ).exclude(status=EventAssignment.Status.DECLINED).order_by().values_list(
        "member__user_id", flat=True
    ).distinct()
    EventUpdateNotice.objects.bulk_create([
        EventUpdateNotice(recipient_id=user_id, event=event, kind=kind, message=message)
        for user_id in recipients
    ], batch_size=200)


def notify_removal(event, assignment):
    if (
        can_notify(event)
        and assignment.member.team_id == event.team_id
        and assignment.member.is_active
        and assignment.member.user.is_active
    ):
        EventUpdateNotice.objects.create(
            recipient_id=assignment.member.user_id,
            event=event,
            kind=EventUpdateNotice.Kind.REMOVED,
            message=f"Sua escalação na função {assignment.function.name} foi removida."[:500],
        )


def notify_repertoire(event):
    notify_assigned(
        event, EventUpdateNotice.Kind.REPERTOIRE,
        "O repertório deste evento foi atualizado. Confira as músicas, tons e ordem de execução.",
    )
