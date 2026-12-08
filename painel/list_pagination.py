"""Pagination over querysets that have already been scoped by the list views."""
from django.core.paginator import Paginator
from django.shortcuts import render

from musicas.models import Song

PAGE_SIZE = 12


def pagination_context(request, page):
    params = request.GET.copy()
    params.pop("page", None)
    return {
        "page_obj": page,
        "pagination_query": params.urlencode(),
    }


def paginate_members(request, members):
    # Page by account, not by team membership. Keep the original visibility
    # scope and all applied filters when retrieving each page's memberships.
    users = members.order_by("user__username", "user_id").values_list(
        "user_id", "user__username"
    ).distinct()
    page = Paginator(users, PAGE_SIZE).get_page(request.GET.get("page"))
    user_ids = [user_id for user_id, _username in page.object_list]
    memberships = members.filter(user_id__in=user_ids).distinct().select_related(
        "user", "team__church"
    ).prefetch_related("functions").order_by(
        "user__username", "user_id", "team__church__name", "team__name", "pk"
    )
    return memberships, pagination_context(request, page)


def render_song_list(request, template_name, context):
    # Preserve the search and permissions from the existing song_list view.
    context = dict(context)
    songs = context["songs"]
    if not hasattr(songs, "order_by"):
        songs = Song.objects.filter(pk__in=[song.pk for song in songs])
    songs = songs.select_related("team").order_by("title", "artist", "pk")
    page = Paginator(songs, PAGE_SIZE).get_page(request.GET.get("page"))
    context["songs"] = page.object_list
    context.update(pagination_context(request, page))
    return render(request, template_name, context)
