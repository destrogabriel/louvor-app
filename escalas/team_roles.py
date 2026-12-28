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
