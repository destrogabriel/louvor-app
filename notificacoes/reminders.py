"""Additional, opt-out reminders calculated at delivery time; never change attendance."""
from datetime import timedelta

from django.db.models import Q

from escalas.models import EventAssignment
from escalas.substitutions import requests_for
from .announcements import announcement_teams, unread_announcements
from .models import ReminderPreference


CONFIRMATION_HOURS = 6
SUBSTITUTION_HOURS = 12
PINNED_HOURS = 24
PINNED_MAX_AGE_DAYS = 7
NONURGENT_INTERVAL_HOURS = 12


def preferences_for(user):
    # No write on GET or from the scheduler. Existing accounts get defaults.
    return ReminderPreference.objects.filter(user=user).first() or ReminderPreference(user=user)


def event_keys(assignments, prefix):
    return {f"{prefix}:{event_id}:{int(start.timestamp())}"
            for event_id, start in assignments.order_by().values_list(
                "event_id", "event__start_at").distinct()}


def reminder_keys(subscription, now, assignments, seen):
    """One reminder per event/time, request or bulletin, per registered device.

    The 24h reminder is independent of reading or attendance confirmation.
    Additional nonurgent nudges share a 12h cooldown; an urgent confirmation
    is never delayed by that cooldown. Unsent eligible keys are not consumed.
    """
    user = subscription.user
    preference = preferences_for(user)
    assignments = assignments.filter(event__start_at__gt=now, member__removed_at__isnull=True)
    keys = set()
    if preference.upcoming:
        keys |= event_keys(assignments.filter(event__start_at__lte=now + timedelta(hours=24)), "r")
    if preference.confirmations:
        keys |= event_keys(assignments.filter(status=EventAssignment.Status.PENDING,
            event__start_at__lte=now + timedelta(hours=CONFIRMATION_HOURS)), "c")

    if not (preference.substitutions or preference.pinned_announcements):
        return keys - seen

    # Only defer the optional, nonurgent reminders; never suppress a new notice
    # or the existing 24h reminder. No retries for a resolved/expired action.
    if subscription.deliveries.filter(delivered_at__gt=now - timedelta(hours=NONURGENT_INTERVAL_HOURS)).filter(
        Q(notice_key__startswith="s:") | Q(notice_key__startswith="p:")
    ).exists():
        return keys - seen

    if preference.substitutions:
        managed = announcement_teams(user, leaders_only=True)
        # requests_for() validates the original confirmed assignment and the
        # event's current publication, status, membership and team scope.
        requests = requests_for(user).filter(team__in=managed, is_open=True,
            event__start_at__gt=now, created_at__lte=now - timedelta(hours=SUBSTITUTION_HOURS)
        ).exclude(requester=user)
        keys.update(f"s:{pk}" for pk in requests.order_by().values_list("pk", flat=True))
    if preference.pinned_announcements:
        bulletins = unread_announcements(user).filter(pinned=True,
            created_at__gte=max(subscription.created_at, now - timedelta(days=PINNED_MAX_AGE_DAYS)),
            created_at__lte=now - timedelta(hours=PINNED_HOURS))
        keys.update(f"p:{pk}" for pk in bulletins.order_by().values_list("pk", flat=True))
    return keys - seen


def reminder_message(reminders):
    categories = {key.split(":", 1)[0] for key in reminders}
    if categories == {"r"}:
        return ("Lembrete de compromisso",
                "Você tem um compromisso nas próximas 24 horas. Confira sua escala e o repertório.")
    if categories <= {"r", "c"} and "c" in categories:
        return ("Confirmação pendente",
                "Você tem escalações próximas aguardando sua resposta. Confira Minhas escalas.")
    if categories == {"s"}:
        return ("Substituições pendentes",
                "Há solicitações de substituição aguardando análise. Confira o aplicativo.")
    if categories == {"p"}:
        return ("Comunicado importante",
                "Há comunicados fixados aguardando sua confirmação de leitura. Confira o mural.")
    return ("Lembretes do Louvor APP",
            "Você tem compromissos ou ações pendentes. Confira o aplicativo.")
