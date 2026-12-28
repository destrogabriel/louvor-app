"""A second leadership permission is not an extra automatic roster slot."""
from collections import defaultdict

from equipe.models import TeamMember
from .models import LeaderBasePreference, WeeklyRotation


def base_leaders(rule):
    return TeamMember.objects.filter(
        team_id__in=(rule.first_base_id, rule.second_base_id),
        team__church_id=rule.church_id, team__is_active=True, team__church__is_active=True,
        user__is_active=True, access_level=TeamMember.AccessLevel.LEADER,
        is_active=True, removed_at__isnull=True,
    )


def rotation_exclusions(rule, *, user_id=None):
    """Read once per batch. Exclude only the secondary base, never the vocals."""
    links = defaultdict(list)
    leaders = base_leaders(rule)
    if user_id is not None:
        leaders = leaders.filter(user_id=user_id)
    for leader_id, team_id in leaders.order_by("created_at", "pk").values_list("user_id", "team_id"):
        links[leader_id].append(team_id)
    dual = {user: teams for user, teams in links.items() if len(teams) == 2}
    overrides = dict(LeaderBasePreference.objects.filter(
        rotation=rule, user_id__in=dual, team_id__in=(rule.first_base_id, rule.second_base_id),
    ).values_list("user_id", "team_id"))
    blocked = {rule.first_base_id: set(), rule.second_base_id: set()}
    for user, (oldest, other) in dual.items():
        secondary = oldest if overrides.get(user) == other else other
        blocked[secondary].add(user)
    return blocked


def excluded_leaders(team):
    try:
        rule = team.church.weekly_rotation
    except WeeklyRotation.DoesNotExist:
        return set()
    if team.pk not in (rule.first_base_id, rule.second_base_id):
        return set()
    return rotation_exclusions(rule)[team.pk]
