"""Public PWA endpoints: never read or include user-specific data."""
from pathlib import Path

from django.http import HttpResponse, JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@require_safe
@never_cache
def pwa_manifest(request):
    return JsonResponse(
        {
            "id": "/",
            "name": "Louvor APP",
            "short_name": "Louvor APP",
            "description": "Organize escalas, repertórios e eventos do ministério de louvor.",
            "lang": "pt-BR",
            "start_url": reverse("painel:dashboard"),
            "scope": "/",
            "display": "standalone",
            "background_color": "#0f172a",
            "theme_color": "#4f46e5",
            "prefer_related_applications": False,
            "icons": [
                {"src": static("painel/pwa/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
                {"src": static("painel/pwa/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
                {"src": static("painel/pwa/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
            ],
        },
        content_type="application/manifest+json",
        json_dumps_params={"ensure_ascii": False},
    )


@require_safe
@never_cache
def pwa_service_worker(request):
    source = Path(__file__).with_name("louvor_service_worker.js").read_bytes()
    return HttpResponse(source, content_type="application/javascript; charset=utf-8")
