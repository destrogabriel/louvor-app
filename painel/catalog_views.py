from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from equipe.models import MinistryFunction
from igrejas.models import Church

from .catalog_forms import ChurchForm, MinistryFunctionForm


CATALOGS = {
    "church": {
        "model": Church,
        "form": ChurchForm,
        "title": "Igrejas",
        "description": "Cadastre e organize as igrejas do aplicativo.",
        "create_title": "Nova igreja",
        "edit_title": "Editar igreja",
        "list_url": "painel:church_list",
        "create_url": "painel:church_create",
        "edit_url": "painel:church_edit",
    },
    "function": {
        "model": MinistryFunction,
        "form": MinistryFunctionForm,
        "title": "Funções",
        "description": "Organize os instrumentos e demais atividades das equipes.",
        "create_title": "Nova função",
        "edit_title": "Editar função",
        "list_url": "painel:function_list",
        "create_url": "painel:function_create",
        "edit_url": "painel:function_edit",
    },
}


def require_admin(user):
    if not (user.is_active and user.is_superuser):
        raise PermissionDenied


def catalog_list(request, kind):
    require_admin(request.user)
    catalog = CATALOGS[kind]
    search = request.GET.get("q", "").strip()
    records = catalog["model"].objects.all()

    if search:
        criteria = Q(name__icontains=search)
        if kind == "church":
            criteria |= Q(city__icontains=search)
        records = records.filter(criteria)

    return render(request, "painel/catalog_list.html", {
        "catalog": catalog,
        "kind": kind,
        "records": records.order_by("name", "pk"),
        "search": search,
    })


def catalog_form(request, kind, pk=None):
    require_admin(request.user)
    catalog = CATALOGS[kind]
    instance = None
    if pk is not None:
        instance = get_object_or_404(catalog["model"], pk=pk)

    form = catalog["form"](
        request.POST if request.method == "POST" else None,
        instance=instance,
    )

    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError:
            form.add_error(None, "Não foi possível salvar. Verifique se já existe um cadastro com estes dados.")
        else:
            messages.success(request, "Cadastro salvo com sucesso!")
            return redirect(catalog["list_url"])

    return render(request, "painel/catalog_form.html", {
        "catalog": catalog,
        "kind": kind,
        "form": form,
        "page_title": catalog["edit_title"] if instance else catalog["create_title"],
    })


@login_required
@require_safe
def church_list(request):
    return catalog_list(request, "church")


@login_required
@require_http_methods(["GET", "POST"])
def church_form(request, pk=None):
    return catalog_form(request, "church", pk)


@login_required
@require_safe
def function_list(request):
    return catalog_list(request, "function")


@login_required
@require_http_methods(["GET", "POST"])
def function_form(request, pk=None):
    return catalog_form(request, "function", pk)
