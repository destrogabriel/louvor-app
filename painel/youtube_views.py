"""Authorized, read-only metadata lookup for the church song library."""
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from equipe.permissions import teams_for
from .youtube_metadata import (
    InvalidYouTubeURL, YouTubeUnavailable, YouTubeServiceError, lookup_video,
)


@never_cache
@login_required
@require_POST
def youtube_preview(request, team_id):
    teams = teams_for(request.user, leaders_only=True)
    if not teams.exists():
        raise PermissionDenied
    get_object_or_404(teams, pk=team_id)
    try:
        metadata = lookup_video(request.POST.get("url", ""))
    except InvalidYouTubeURL as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except YouTubeUnavailable:
        return JsonResponse({"error": "Não foi possível consultar esse vídeo. Ele pode estar privado, indisponível ou com restrição. Você pode preencher os campos manualmente."}, status=422)
    except YouTubeServiceError:
        return JsonResponse({"error": "O YouTube não respondeu corretamente. Tente novamente ou preencha os campos manualmente."}, status=502)
    return JsonResponse(metadata)
