from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from equipe.permissions import can_manage_team, teams_for
from escalas.models import Event
from escalas.publication import visible_events_for
from musicas.models import EventSong
from notificacoes.services import notify_repertoire

from .repertoire_forms import RepertoireForm


def get_event(request, event_pk, *, manage=False, lock=False):
    events = visible_events_for(request.user).select_related("team")
    if manage:
        events = events.filter(
            team__in=teams_for(request.user, leaders_only=True),
            status=Event.Status.SCHEDULED,
        )
    if lock:
        # Serializa as alterações do repertório de um mesmo evento.
        events = events.select_for_update(of=("self",))
    return get_object_or_404(events, pk=event_pk)


def event_items(event):
    # O filtro também impede leitura de uma música de outra equipe se
    # algum registro inválido tiver sido criado fora desta interface.
    return EventSong.objects.filter(
        event=event, song__team_id=event.team_id
    ).select_related("song").order_by("position", "pk")


def next_position(event):
    last = EventSong.objects.filter(event=event).aggregate(
        last=Max("position")
    )["last"]
    return (last or 0) + 1


@login_required
@require_http_methods(["GET", "POST"])
def repertoire(request, event_pk):
    form = None
    if request.method == "POST":
        try:
            with transaction.atomic():
                event = get_event(request, event_pk, manage=True, lock=True)
                form = RepertoireForm(request.POST, event=event)
                if form.is_valid():
                    item = form.save(commit=False)
                    item.position = next_position(event)
                    item.save()
                    notify_repertoire(event)
                    messages.success(request, "Música adicionada ao repertório.")
                    return redirect("painel:repertoire", event_pk=event.pk)
        except IntegrityError:
            if form is None:
                raise
            form.add_error(None, "Não foi possível adicionar a música. Tente novamente.")
        can_manage = True
    else:
        event = get_event(request, event_pk)
        can_manage = (
            event.status == Event.Status.SCHEDULED
            and can_manage_team(request.user, event.team)
        )
        if can_manage:
            form = RepertoireForm(event=event)

    return render(request, "painel/repertoire.html", {
        "event": event,
        "items": event_items(event),
        "form": form,
        "can_manage": can_manage,
    })


@login_required
@require_http_methods(["GET", "POST"])
def repertoire_edit(request, event_pk, pk):
    if request.method == "POST":
        with transaction.atomic():
            event = get_event(request, event_pk, manage=True, lock=True)
            item = get_object_or_404(event_items(event), pk=pk)
            form = RepertoireForm(request.POST, instance=item, event=event)
            if form.is_valid():
                changed = form.has_changed()
                form.save()
                if changed:
                    notify_repertoire(event)
                messages.success(request, "Música atualizada.")
                return redirect("painel:repertoire", event_pk=event.pk)
    else:
        event = get_event(request, event_pk, manage=True)
        item = get_object_or_404(event_items(event), pk=pk)
        form = RepertoireForm(instance=item, event=event)

    return render(request, "painel/repertoire_edit.html", {
        "event": event,
        "item": item,
        "form": form,
    })


@login_required
@require_POST
@transaction.atomic
def repertoire_move(request, event_pk, pk):
    event = get_event(request, event_pk, manage=True, lock=True)
    items = event_items(event)
    item = get_object_or_404(items, pk=pk)
    direction = request.POST.get("direction")
    if direction == "up":
        neighbor = items.filter(position__lt=item.position).order_by("-position").first()
    elif direction == "down":
        neighbor = items.filter(position__gt=item.position).order_by("position").first()
    else:
        return HttpResponseBadRequest("Direção inválida.")

    if neighbor is not None:
        original = item.position
        target = neighbor.position
        # Posição temporária livre para não violar a restrição de unicidade.
        EventSong.objects.filter(pk=item.pk).update(position=next_position(event))
        EventSong.objects.filter(pk=neighbor.pk).update(position=original)
        EventSong.objects.filter(pk=item.pk).update(position=target)
        notify_repertoire(event)

    return redirect("painel:repertoire", event_pk=event.pk)


@login_required
@require_POST
@transaction.atomic
def repertoire_remove(request, event_pk, pk):
    event = get_event(request, event_pk, manage=True, lock=True)
    item = get_object_or_404(event_items(event), pk=pk)
    item.delete()
    notify_repertoire(event)
    messages.success(request, "Música removida do repertório. A biblioteca foi preservada.")
    return redirect("painel:repertoire", event_pk=event.pk)
