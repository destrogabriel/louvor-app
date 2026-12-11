from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from notificacoes.announcements import (announcement_teams, current_recipients, managed_announcements,
                                         visible_announcements, with_read_state)
from notificacoes.models import AnnouncementRead
from .announcement_forms import AnnouncementForm


@login_required
@never_cache
@require_safe
def announcement_list(request):
    can_publish = announcement_teams(request.user, leaders_only=True).exists()
    archived = request.GET.get("filtro") == "arquivados"
    if archived and not can_publish:
        raise PermissionDenied
    items = managed_announcements(request.user).filter(archived_at__isnull=False) if archived else visible_announcements(request.user)
    items = with_read_state(items, request.user).select_related("church", "team", "author")
    page_obj = Paginator(items, 15).get_page(request.GET.get("page"))
    return render(request, "painel/announcements.html", {
        "page_obj": page_obj, "can_publish": can_publish, "archived": archived,
        "pagination_query": "filtro=arquivados" if archived else "",
    })


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def announcement_create(request):
    if not announcement_teams(request.user, leaders_only=True).exists():
        raise PermissionDenied
    form = AnnouncementForm(request.POST if request.method == "POST" else None, user=request.user)
    if request.method == "POST" and form.is_valid():
        item = form.save()
        messages.success(request, "Comunicado publicado.")
        return redirect("painel:announcement_detail", pk=item.pk)
    return render(request, "painel/announcement_form.html", {"form": form})


@login_required
@never_cache
@require_safe
def announcement_detail(request, pk):
    managed = managed_announcements(request.user)
    can_manage = managed.filter(pk=pk).exists()
    scope = managed if can_manage else visible_announcements(request.user)
    item = get_object_or_404(with_read_state(scope, request.user).select_related("church", "team", "author"), pk=pk)
    context = {"item": item, "can_manage": can_manage}
    if can_manage:
        recipients = current_recipients(item)
        context.update({
            "recipient_count": recipients.count(),
            "read_count": recipients.filter(announcement_read_at__isnull=False).count(),
            "recipient_page": Paginator(recipients, 25).get_page(request.GET.get("page")),
        })
    return render(request, "painel/announcement_detail.html", context)


@login_required
@never_cache
@require_POST
@transaction.atomic
def announcement_read(request, pk):
    item = get_object_or_404(visible_announcements(request.user).select_for_update(of=("self",)), pk=pk)
    AnnouncementRead.objects.get_or_create(announcement=item, user=request.user)
    messages.success(request, "Leitura confirmada.")
    return redirect("painel:announcement_detail", pk=pk)


@login_required
@never_cache
@require_POST
@transaction.atomic
def announcement_manage(request, pk):
    item = get_object_or_404(managed_announcements(request.user).select_for_update(of=("self",)),
                             pk=pk, archived_at__isnull=True)
    action = request.POST.get("action")
    if action == "archive":
        item.archived_at = timezone.now()
        item.pinned = False
        item.save(update_fields=["archived_at", "pinned"])
        messages.success(request, "Comunicado arquivado. O histórico de leituras foi preservado.")
        return redirect("painel:announcement_list")
    if action not in {"pin", "unpin"}:
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest("Ação inválida.")
    item.pinned = action == "pin"
    item.save(update_fields=["pinned"])
    messages.success(request, "Comunicado fixado." if item.pinned else "Comunicado desafixado.")
    return redirect("painel:announcement_detail", pk=pk)
