from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.http import HttpResponseBadRequest
from django.utils import timezone
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from equipe.permissions import can_manage_team, teams_for
from escalas.models import Event
from escalas.publication import visible_events_for, manageable_events_for, managed_participants, readable_events_for
from musicas.permissions import library_for
from musicas.models import EventSong
from notificacoes.services import notify_repertoire

from .event_reuse import can_reuse
from .repertoire_forms import LibraryRepertoireForm, RepertoireForm


def get_event(request, event_pk, *, manage=False, lock=False):
    events = (visible_events_for(request.user) if manage else readable_events_for(request.user)).select_related("team")
    if manage:
        events = events.filter(
            pk__in=manageable_events_for(request.user),
            status=Event.Status.SCHEDULED,
        )
    if lock:
        # Serializa as alterações do repertório de um mesmo evento.
        events = events.select_for_update(of=("self",))
    return get_object_or_404(events, pk=event_pk)


def event_items(event):
    # Repertorio compartilhado dentro da mesma igreja. Nunca expose
    # uma musica vinculada indevidamente de outra igreja.
    return EventSong.objects.filter(
        event=event, song__team__church_id=event.team.church_id
    ).select_related("song__team").order_by("position", "pk")


def next_position(event):
    last = EventSong.objects.filter(event=event).aggregate(
        last=Max("position")
    )["last"]
    return (last or 0) + 1


@login_required
@require_http_methods(["GET", "POST"])
def repertoire(request, event_pk):
    form = None
    search = request.GET.get("q", "").strip()[:150]
    if request.method == "POST":
        try:
            with transaction.atomic():
                event = get_event(request, event_pk, manage=True, lock=True)
                form = RepertoireForm(request.POST, event=event, user=request.user)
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
            and managed_participants(request.user, event).exists()
        )
        if can_manage:
            form = RepertoireForm(event=event, user=request.user)

    # Restrict the displayed choices, not the POST authorization queryset.
    # A search never changes which songs the user is allowed to add.
    if form is not None and request.method == "GET" and search:
        field = form.fields["song"]
        field.queryset = field.queryset.filter(Q(title__icontains=search) | Q(artist__icontains=search))
    new_song_team = managed_participants(request.user, event).order_by("pk").first() if can_manage else None
    return render(request, "painel/repertoire.html", {
        "event": event,
        "items": event_items(event),
        "form": form,
        "can_manage": can_manage,
        "can_reuse_programming": can_reuse(event, can_manage),
        "management_view": can_manage,
        "can_edit_event": event.status == Event.Status.SCHEDULED and can_manage_team(request.user, event.team),
        "new_song_team": new_song_team,
        "search": search,
        "can_view_scale": True,  # same authorized read scope as event details
        "available_songs": (
            form.fields["song"].queryset.exists() if form is not None else False
        ),
    })


@login_required
@require_http_methods(["GET", "POST"])
def repertoire_edit(request, event_pk, pk):
    if request.method == "POST":
        with transaction.atomic():
            event = get_event(request, event_pk, manage=True, lock=True)
            item = get_object_or_404(event_items(event), pk=pk)
            form = RepertoireForm(request.POST, instance=item, event=event, user=request.user)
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
        form = RepertoireForm(instance=item, event=event, user=request.user)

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


@login_required
@require_http_methods(["GET", "POST"])
def repertoire_add_from_library(request, pk):
    # Biblioteca da mesma igreja, com destino restrito a eventos que o líder gerencia.
    managed_churches = teams_for(request.user, leaders_only=True).order_by().values("church_id")
    source_songs = library_for(request.user).filter(
        is_active=True, team__church_id__in=managed_churches,
    ).select_related("team__church")
    song = get_object_or_404(source_songs, pk=pk)
    form = LibraryRepertoireForm(
        request.POST if request.method == "POST" else None,
        user=request.user, song=song,
    )

    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                # Serializa contra publicacao, cancelamento, edicao e
                # reordenacao do mesmo evento. Revalida o escopo no POST.
                event = get_event(
                    request, form.cleaned_data["event"].pk,
                    manage=True, lock=True,
                )
                song = get_object_or_404(
                    source_songs.select_for_update(of=("self",)), pk=pk,
                )
                if event.team.church_id != song.team.church_id:
                    form.add_error("event", "Selecione um evento da mesma igreja.")
                elif event.end_at <= timezone.now():
                    form.add_error("event", "Este evento já foi encerrado.")
                else:
                    entry = RepertoireForm({
                        "song": song.pk,
                        "execution_key": form.cleaned_data["execution_key"],
                        "notes": form.cleaned_data["notes"],
                    }, event=event, user=request.user)
                    if entry.is_valid():
                        item = entry.save(commit=False)
                        item.position = next_position(event)
                        item.save()
                        notify_repertoire(event)
                        messages.success(request, "Música adicionada ao repertório.")
                        return redirect("painel:repertoire", event_pk=event.pk)
                    for errors in entry.errors.values():
                        for error in errors:
                            form.add_error(None, error)
        except IntegrityError:
            form.add_error(None, "Não foi possível adicionar a música. Confira se já está no repertório.")

    return render(request, "painel/repertoire_library_add.html", {
        "song": song,
        "form": form,
        "available_events": form.fields["event"].queryset.exists(),
    })
