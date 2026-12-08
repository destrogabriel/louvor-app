from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from equipe.permissions import teams_for
from igrejas.models import Church, ChurchLogo
from .branding_forms import ChurchLogoForm


@login_required
@never_cache
@require_safe
def church_logo_image(request, pk):
    logos = ChurchLogo.objects.all()
    if not (request.user.is_active and request.user.is_superuser):
        logos = logos.filter(church_id__in=teams_for(request.user).values("church_id"))
    logo = get_object_or_404(logos, church_id=pk)
    response = HttpResponse(bytes(logo.image), content_type="image/png")
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_http_methods(["GET", "POST"])
def church_logo_manage(request, pk):
    if not (request.user.is_active and request.user.is_superuser):
        raise PermissionDenied
    church = get_object_or_404(Church, pk=pk)
    form = ChurchLogoForm(request.POST if request.method == "POST" else None,
                          request.FILES if request.method == "POST" else None)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "remove":
            ChurchLogo.objects.filter(church=church).delete()
            messages.success(request, "Logo removida.")
            return redirect("painel:church_logo_manage", pk=pk)
        if action != "upload":
            return HttpResponseBadRequest("Ação inválida.")
        if form.is_valid():
            with transaction.atomic():
                ChurchLogo.objects.update_or_create(church=church, defaults={"image": form.cleaned_data["logo"]})
            messages.success(request, "Logo atualizada com sucesso!")
            return redirect("painel:church_logo_manage", pk=pk)
    return render(request, "painel/church_logo.html", {
        "church": church, "form": form,
        "has_logo": ChurchLogo.objects.filter(church=church).exists(),
    })
