from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from .list_pagination import render_song_list
from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponseBadRequest
from django.urls import reverse
from django.contrib import messages

from equipe.permissions import teams_for
from musicas.permissions import library_for
from igrejas.models import Church
from escalas.models import Event

from .music_forms import SongForm
from .repertoire_permissions import minister_assignments_for, library_creation_teams, repertoire_events_for


@login_required
def song_list(request):

    search = request.GET.get("q", "").strip()

    managed_teams = list(
        teams_for(request.user, leaders_only=True).select_related("church")
        .order_by("church__name", "church_id", "name", "pk")
    )
    # Keep the original team on each song. Offer one creation link per church.
    library_by_church = {}
    for team in managed_teams:
        library_by_church.setdefault(team.church_id, team)
    for team in library_creation_teams(request.user).select_related("church").order_by("church__name", "church_id", "name", "pk"):
        library_by_church.setdefault(team.church_id, team)
    library_choices = sorted(library_by_church.values(), key=lambda team: (team.church.name, team.church_id))
    managed_church_ids = {team.church_id for team in managed_teams}
    repertoire_church_ids = managed_church_ids | set(
        minister_assignments_for(request.user).order_by().values_list("event__team__church_id", flat=True)
    )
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
        "library_choices": library_choices,
        "managed_church_ids": managed_church_ids,
        "repertoire_church_ids": repertoire_church_ids,
    })


@login_required
def song_form(request, team_id=None, pk=None):

    teams = teams_for(
        request.user,
        leaders_only=True
    )

    create_teams = library_creation_teams(request.user)
    if not (teams if pk is not None else create_teams).exists():
        raise PermissionDenied

    song = None

    if pk is not None:
        editable = library_for(request.user).filter(
            team__church_id__in=teams.order_by().values("church_id"),
        )
        song = get_object_or_404(
            editable.select_related("team__church"),
            pk=pk,
        )

        team = song.team

    else:
        team = get_object_or_404(
            create_teams,
            pk=team_id
        )

    manages_origin = teams.filter(pk=team.pk).exists()
    minister_create = pk is None and not manages_origin
    return_event = None
    if pk is None and request.GET.get("evento"):
        try:
            event_id = int(request.GET["evento"])
        except (ValueError, OverflowError):
            return HttpResponseBadRequest("Evento inválido.")
        if not 0 < event_id <= 9223372036854775807:
            return HttpResponseBadRequest("Evento inválido.")
        return_event = get_object_or_404(
            repertoire_events_for(request.user), pk=event_id,
            status=Event.Status.SCHEDULED, team__church_id=team.church_id,
        )
        if minister_create and not minister_assignments_for(request.user).filter(
            event=return_event, member__team=team,
        ).exists():
            raise PermissionDenied

    form = SongForm(
        request.POST if request.method == "POST" else None,
        instance=song,
        team=team,
        can_set_active=manages_origin,
    )

    if request.method == "POST":
        try:
            with transaction.atomic():
                # Serialize library creations/renames in the same church.
                Church.objects.select_for_update().get(pk=team.church_id)
                if pk is not None and not editable.filter(
                    pk=pk, team=team, team__church_id=team.church_id,
                ).exists():
                    raise PermissionDenied
                if manages_origin and not teams.filter(pk=team.pk, church_id=team.church_id).exists():
                    raise PermissionDenied
                if minister_create and not create_teams.filter(pk=team.pk, church_id=team.church_id).exists():
                    raise PermissionDenied
                if return_event is not None and not repertoire_events_for(request.user).filter(
                    pk=return_event.pk, team__church_id=team.church_id,
                ).exists():
                    raise PermissionDenied
                if return_event is not None and minister_create and not minister_assignments_for(
                    request.user
                ).filter(event=return_event, member__team=team).exists():
                    raise PermissionDenied
                if form.is_valid():
                    saved_song = form.save()
                    if return_event is not None:
                        messages.success(request, "Música cadastrada na biblioteca. Selecione-a para incluir no repertório.")
                        url = reverse("painel:repertoire", kwargs={"event_pk": return_event.pk})
                        return redirect(url + "?" + urlencode({"q": saved_song.title[:150]}) + "#adicionar-musica")
                    return redirect("painel:song_list")
        except IntegrityError:
            form.add_error(None, "Não foi possível salvar a música.")

    return render(request, "painel/song_form.html", {
        "form": form,
        "team": team,
        "return_event": return_event,
        "page_title": (
            "Editar música" if song else "Nova música"
        ),
    })
