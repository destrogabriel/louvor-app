"""Category boundaries follow the church's actual rotation configuration."""
from equipe.models import MinistryFunction
from .models import WeeklyRotation


def team_categories(team_id, church):
    try:
        rule = church.weekly_rotation
    except WeeklyRotation.DoesNotExist:
        return ()
    if team_id == rule.worship_team_id:
        return (MinistryFunction.Category.VOCAL, MinistryFunction.Category.MINISTRY)
    if team_id in (rule.first_base_id, rule.second_base_id):
        return (MinistryFunction.Category.INSTRUMENT,)
    return ()  # Independent teams may have their own mixed formation.


def team_functions(team, queryset=None):
    if queryset is None:
        queryset = MinistryFunction.objects.all()
    categories = team_categories(team.pk, team.church)
    if categories:
        queryset = queryset.filter(category__in=categories)
    return queryset.filter(is_active=True)


def invitation_roles(teams):
    """Return only active choices for the inviter's authorized teams.

    The weekly configuration identifies worship and instrumental teams.
    For independent groups, use their active members' existing roles.
    """
    categories = {t.pk: team_categories(t.pk, t.church) for t in teams}
    independent = {pk: set() for pk, allowed in categories.items() if not allowed}
    if independent:
        links = MinistryFunction.objects.filter(
            is_active=True, memberships__team_id__in=independent,
            memberships__is_active=True, memberships__removed_at__isnull=True,
            memberships__user__is_active=True,
        ).order_by().values_list("memberships__team_id", "pk").distinct()
        for team_id, role_id in links:
            independent[team_id].add(role_id)
    roles = list(MinistryFunction.objects.filter(is_active=True).order_by("name", "pk")
                 .values_list("pk", "name", "category"))
    return {
        str(team_id): [(str(pk), name) for pk, name, category in roles
                       if (category in allowed if allowed else pk in independent[team_id])]
        for team_id, allowed in categories.items()
    }
