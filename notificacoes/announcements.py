"""Shared bulletin scope for the UI, unread counts and background push delivery."""
from django.contrib.auth import get_user_model
from django.db.models import Exists, F, OuterRef, Q, Subquery

from equipe.models import TeamMember
from equipe.permissions import teams_for
from .models import Announcement, AnnouncementRead


def announcement_teams(user, *, leaders_only=False):
    teams = teams_for(user, leaders_only=leaders_only)
    if not user.is_authenticated or not user.is_active or user.is_superuser:
        return teams
    links = TeamMember.objects.filter(user=user, is_active=True, removed_at__isnull=True)
    if leaders_only:
        links = links.filter(access_level=TeamMember.AccessLevel.LEADER)
    return teams.filter(pk__in=links.order_by().values("team_id"))


def _scoped(teams, *, church_wide):
    # Defend against inconsistent legacy/directly inserted rows too.
    scope = Q(team__in=teams, church_id=F("team__church_id"))
    if church_wide:
        scope |= Q(team__isnull=True, church_id__in=teams.order_by().values("church_id"))
    return Announcement.objects.filter(scope, church__is_active=True)


def managed_announcements(user):
    return _scoped(announcement_teams(user, leaders_only=True), church_wide=user.is_superuser)


def visible_announcements(user):
    if not user.is_authenticated or not user.is_active:
        return Announcement.objects.none()
    return _scoped(announcement_teams(user), church_wide=True).filter(archived_at__isnull=True)


def with_read_state(queryset, user):
    receipts = AnnouncementRead.objects.filter(announcement_id=OuterRef("pk"), user_id=user.pk)
    return queryset.annotate(announcement_seen=Exists(receipts))


def unread_announcements(user):
    return with_read_state(visible_announcements(user), user).filter(announcement_seen=False)


def current_recipients(announcement):
    """Current active roster, deduplicated across teams, not a historical snapshot."""
    memberships = TeamMember.objects.filter(
        is_active=True, removed_at__isnull=True, user__is_active=True,
        team__is_active=True, team__church_id=announcement.church_id,
        team__church__is_active=True,
    )
    if announcement.team_id:
        memberships = memberships.filter(team_id=announcement.team_id)
    receipts = AnnouncementRead.objects.filter(announcement=announcement, user_id=OuterRef("pk"))
    return get_user_model().objects.filter(pk__in=memberships.order_by().values("user_id")).annotate(
        announcement_read_at=Subquery(receipts.values("read_at")[:1])
    ).order_by("first_name", "last_name", "username", "pk")
