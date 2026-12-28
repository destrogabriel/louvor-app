"""Event-specific repertoire authority, independent of schedule management."""
from django.db.models import F, Q
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from equipe.permissions import teams_for
from escalas.models import Event, EventAssignment
from escalas.publication import manageable_events_for, own_assignments_for


def minister_assignments_for(user):
    """Only active, non-declined minister assignments on published open events.

    Use the configured role or the canonical minister names, never all roles
    in the ministry category (which also contains directors and conductors).
    """
    return own_assignments_for(user).filter(
        member__removed_at__isnull=True,
        member__functions=F("function_id"),
        function__is_active=True,
        function__category=MinistryFunction.Category.MINISTRY,
        event__end_at__gt=timezone.now(),
    ).exclude(status=EventAssignment.Status.DECLINED).filter(
        Q(function_id=F("event__team__church__weekly_rotation__minister_id"))
        | Q(function__name__iexact="Ministro de louvor")
        | Q(function__name__iexact="Ministro")
    )


def repertoire_events_for(user):
    """Only extend access across teams for published, ongoing or future events."""
    managed = manageable_events_for(user).order_by().values("pk")
    assigned = minister_assignments_for(user).order_by().values("event_id")
    churches = teams_for(user, leaders_only=True).order_by().values("church_id")
    shared = Q(
        team__church_id__in=churches, team__is_active=True,
        is_published=True, end_at__gt=timezone.now(),
    )
    return Event.objects.filter(
        Q(pk__in=managed) | shared | Q(pk__in=assigned),
        status=Event.Status.SCHEDULED,
    )


def repertoire_church_scope(user):
    """Churches where library-to-event addition may be offered."""
    return (
        Q(team__church_id__in=teams_for(user, leaders_only=True).order_by().values("church_id"))
        | Q(team__church_id__in=minister_assignments_for(user).order_by().values("event__team__church_id"))
    )


def minister_library_teams(user):
    """Active ministry qualifications, independent of being scheduled today."""
    memberships = TeamMember.objects.filter(
        Q(functions__pk=F("team__church__weekly_rotation__minister_id"))
        | Q(functions__name__iexact="Ministro de louvor")
        | Q(functions__name__iexact="Ministro"),
        user=user, is_active=True, removed_at__isnull=True,
        team__in=teams_for(user), functions__is_active=True,
        functions__category=MinistryFunction.Category.MINISTRY,
    )
    return Team.objects.filter(pk__in=memberships.order_by().values("team_id"))


def library_creation_teams(user):
    return Team.objects.filter(
        Q(pk__in=teams_for(user, leaders_only=True))
        | Q(pk__in=minister_library_teams(user))
    )
