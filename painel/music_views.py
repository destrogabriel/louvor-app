from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from .list_pagination import render_song_list
from django.shortcuts import render, redirect, get_object_or_404

from equipe.permissions import teams_for
from musicas.models import Song
from musicas.permissions import library_for
from igrejas.models import Church

from .music_forms import SongForm


@login_required
def song_list(request):

    search = request.GET.get("q", "").strip()

    teams = teams_for(request.user)

    managed_teams = teams_for(
        request.user,
        leaders_only=True
    )

    managed_ids = list(
        managed_teams.values_list("id", flat=True)
    )

    managed_church_ids = set(managed_teams.values_list("church_id", flat=True))
    songs = library_for(request.user)

    if search:
        songs = songs.filter(
            Q(title__icontains=search) |
            Q(artist__icontains=search)
        )

    songs = songs.select_related("team__church")

    return render_song_list(request, "painel/songs.html", {
        "songs": songs,
        "search": search,
        "managed_teams": managed_teams,
        "managed_ids": managed_ids,
        "managed_church_ids": managed_church_ids,
    })


@login_required
def song_form(request, team_id=None, pk=None):

    teams = teams_for(
        request.user,
        leaders_only=True
    )

    if not teams.exists():
        raise PermissionDenied

    song = None

    if pk is not None:
        song = get_object_or_404(
            Song,
            pk=pk,
            team__in=teams
        )

        team = song.team

    else:
        team = get_object_or_404(
            teams,
            pk=team_id
        )

    form = SongForm(
        request.POST if request.method == "POST" else None,
        instance=song,
        team=team
    )

    if request.method == "POST":
        try:
            with transaction.atomic():
                # Serialize library creations/renames in the same church.
                Church.objects.select_for_update().get(pk=team.church_id)
                if form.is_valid():
                    form.save()
                    return redirect("painel:song_list")
        except IntegrityError:
            form.add_error(None, "Não foi possível salvar a música.")

    return render(request, "painel/song_form.html", {
        "form": form,
        "team": team,
        "page_title": (
            "Editar música" if song else "Nova música"
        ),
    })