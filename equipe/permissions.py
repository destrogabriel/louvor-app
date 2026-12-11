from django.db.models import Q

from .models import Team, TeamMember


def teams_for(user, leaders_only=False):
    if not user.is_authenticated or not user.is_active:
        return Team.objects.none()

    teams = Team.objects.filter(
        is_active=True,
        church__is_active=True
    )

    if user.is_superuser:
        return teams

    filters = {
        "memberships__user": user,
        "memberships__is_active": True,
    }

    if leaders_only:
        filters["memberships__access_level"] = (
            TeamMember.AccessLevel.LEADER
        )

    return teams.filter(**filters).distinct()


def can_manage_team(user, team):
    return teams_for(
        user, leaders_only=True
    ).filter(pk=team.pk).exists()


def visible_memberships_for(user):
    """Same directory scope for lists, filters and direct member details."""
    managed = teams_for(user, leaders_only=True)
    return TeamMember.objects.filter(team__in=teams_for(user), removed_at__isnull=True).filter(
        Q(team__in=managed) | Q(is_active=True, user__is_active=True)
    )
