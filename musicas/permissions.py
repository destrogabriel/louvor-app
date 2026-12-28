"""Shared music library, scoped to churches with active memberships."""
from django.db.models import Q
from equipe.permissions import teams_for
from .models import Song


def library_for(user):
    churches = teams_for(user).order_by().values("church_id")
    managed = teams_for(user, leaders_only=True)
    # Active songs are shared church-wide. Archived songs stay with the
    # leaders of the original team.
    return Song.objects.filter(team__church_id__in=churches).filter(
        Q(is_active=True) | Q(team__in=managed)
    )
