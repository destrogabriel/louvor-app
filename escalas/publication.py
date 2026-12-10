"""Shared event and assignment authorization without duplicating event rows."""
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from equipe.permissions import teams_for
from .models import Event, EventAssignment


def events_for_teams(teams):
    # A subquery instead of a many-to-many join: counts and row locks stay valid.
    links = Event.additional_teams.through.objects.filter(
        team_id__in=teams,
        team__church_id=F("event__team__church_id"),
    ).values("event_id")
    return Event.objects.filter(
        Q(team__in=teams) | Q(pk__in=links),
        team__church__is_active=True,
    )


def visible_events_for(user):
    accessible = events_for_teams(teams_for(user))
    managed = manageable_events_for(user)
    return accessible.filter(Q(is_published=True) | Q(pk__in=managed))


def church_calendar_events_for(user):
    """Publicada para integrantes ativos da mesma igreja, sem escala pessoal."""
    churches = teams_for(user).order_by().values("church_id")
    return Event.objects.filter(
        team__church_id__in=churches,
        team__church__is_active=True,
        status=Event.Status.SCHEDULED,
        is_published=True,
    )


def readable_events_for(user):
    """Consulta geral: eventos publicados da igreja e acesso preexistente.

    Nao usar esta selecao para autorizar alteracoes ou exibir escalas privadas.
    """
    return Event.objects.filter(
        Q(pk__in=visible_events_for(user).order_by().values("pk"))
        | Q(pk__in=church_calendar_events_for(user).order_by().values("pk"))
    )


def manageable_events_for(user):
    """Leaders of any participating team can manage their own assignments."""
    return events_for_teams(teams_for(user, leaders_only=True))


def managed_participants(user, event):
    return teams_for(user, leaders_only=True).filter(
        pk__in=[team.pk for team in event.participating_teams]
    )


def valid_assignments(queryset):
    """Reject invalid links even if a legacy/admin write bypassed model clean."""
    links = Event.additional_teams.through.objects.filter(
        event_id=OuterRef("event_id"), team_id=OuterRef("member__team_id"),
    )
    return queryset.filter(
        member__team__church_id=F("event__team__church_id"),
    ).filter(Q(member__team_id=F("event__team_id")) | Exists(links))


def own_assignments_for(user):
    """Published, scheduled assignments in the user's active teams."""
    return valid_assignments(EventAssignment.objects.filter(
        member__user=user,
        member__is_active=True,
        member__team__in=teams_for(user),
        event__status=Event.Status.SCHEDULED,
        event__is_published=True,
    ))


def own_future_assignments(user):
    return own_assignments_for(user).filter(event__start_at__gt=timezone.now())


def agenda_events_for(user, management=False):
    """Personal agenda by default; management lists only managed events."""
    if management:
        return manageable_events_for(user).filter(status=Event.Status.SCHEDULED)
    assignments = own_assignments_for(user).exclude(status=EventAssignment.Status.DECLINED)
    return visible_events_for(user).filter(
        status=Event.Status.SCHEDULED, is_published=True,
    ).filter(Exists(assignments.filter(event_id=OuterRef("pk"))))

