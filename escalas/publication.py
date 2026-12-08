"""Querysets de visibilidade para eventos e suas programações."""
from django.db.models import Q

from equipe.permissions import teams_for
from .models import Event


def visible_events_for(user):
    """Publicados nas equipes acessíveis; rascunhos apenas nas que lidera."""
    events = Event.objects.filter(team__in=teams_for(user))
    return events.filter(
        Q(is_published=True)
        | Q(team__in=teams_for(user, leaders_only=True))
    )
