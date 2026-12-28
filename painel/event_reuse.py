"""Copy selected programming into a future draft; never publish or overwrite."""
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from equipe.models import TeamMember
from escalas.models import Event, EventAssignment
from escalas.publication import (
    events_for_teams, manageable_events_for, managed_participants,
    readable_events_for, valid_assignments,
)
from musicas.models import EventSong, Song
from musicas.permissions import library_for


class ReuseSourceForm(forms.Form):
    source = forms.ModelChoiceField(
        queryset=Event.objects.none(), label="Evento de origem",
        empty_label="Selecione um culto ou evento anterior",
    )

    def __init__(self, *args, sources, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["source"].queryset = sources
        self.fields["source"].label_from_instance = self.event_label

    @staticmethod
    def event_label(event):
        when = timezone.localtime(event.start_at).strftime("%d/%m/%Y %H:%M")
        return f"{when} — {event.title} — {event.primary_team_label}"


def can_reuse(event, can_manage):
    return bool(can_manage and not event.is_published
                and event.status == Event.Status.SCHEDULED
                and event.start_at > timezone.now())


def source_events(user, target, mode, teams):
    sources = readable_events_for(user).filter(
        team__church_id=target.team.church_id,
        status=Event.Status.SCHEDULED,
        start_at__lt=target.start_at,
    ).exclude(pk=target.pk)
    if mode == "escala":
        # A leader may copy only a participating team they currently manage.
        sources = sources.filter(pk__in=events_for_teams(teams))
    return sources.select_related("team__church__weekly_rotation").prefetch_related(
        "additional_teams"
    ).order_by("-start_at", "-pk")


def _reason(exc):
    return " ".join(exc.messages) if isinstance(exc, ValidationError) else "Conflito de dados. Revise a escala ou o repertório."


def _validate_and_save(obj, apply):
    """Each failed insert rolls back its own savepoint, not the whole copy."""
    try:
        with transaction.atomic():
            obj.full_clean()
            if apply:
                obj.save()
    except (ValidationError, IntegrityError) as exc:
        return _reason(exc)
    return ""


def assignment_rows(source, target, teams, *, apply=False):
    rows = []
    # Restrict both source and destination to the same authorized memberships.
    old = list(valid_assignments(source.assignments.filter(member__team__in=teams))
               .select_related("member__user", "member__team__church", "function")
               .order_by("member__team__name", "member__user_id", "pk"))
    if apply:
        # Match the existing assignment editor's row-lock strategy. Stable order.
        list(TeamMember.objects.filter(pk__in=[item.member_id for item in old], team__in=teams)
             .order_by("pk").select_for_update(of=("self",)))
        # Reload after acquiring locks so validation sees current membership state.
        old = list(valid_assignments(source.assignments.filter(member__team__in=teams))
                   .select_related("member__user", "member__team__church", "function")
                   .order_by("member__team__name", "member__user_id", "pk"))
    existing = set(target.assignments.values_list("member_id", "function_id"))
    occupied = {(uid, EventAssignment.exclusive_function_group(category))
                for uid, category in EventAssignment.active_exclusive_assignments(target.pk)
                .values_list("member__user_id", "function__category")}
    for item in old:
        name = item.member.user.get_full_name().strip() or "Integrante"
        row = {"title": name, "detail": f"{item.member.team.name} · {item.function.name}"}
        key = (item.member_id, item.function_id)
        group = EventAssignment.exclusive_function_group(item.function.category)
        group_key = (item.member.user_id, group)
        if item.status == EventAssignment.Status.DECLINED:
            reason = "Escalação recusada na origem."
        elif key in existing:
            reason = "Já existe no destino; registro preservado."
        elif group and group_key in occupied:
            reason = "Já possui uma função deste grupo no destino."
        else:
            candidate = EventAssignment(event=target, member=item.member, function=item.function,
                                        status=EventAssignment.Status.PENDING, notes="")
            reason = _validate_and_save(candidate, apply)
            if not reason:
                existing.add(key)
                if group:
                    occupied.add(group_key)
        rows.append({**row, "eligible": not reason, "reason": reason})
    return rows


def repertoire_rows(source, target, user, *, apply=False):
    old = list(EventSong.objects.filter(event=source, song__team__church_id=target.team.church_id)
               .select_related("song__team").order_by("position", "pk"))
    songs = Song.objects.filter(pk__in=[item.song_id for item in old],
                                team__church_id=target.team.church_id)
    if apply:
        songs = songs.order_by("pk").select_for_update(of=("self",))
    songs_by_id = {song.pk: song for song in songs.select_related("team")}
    allowed = set(library_for(user).filter(is_active=True, pk__in=songs_by_id).values_list("pk", flat=True))
    existing = set(target.repertoire_items.values_list("song_id", flat=True))
    position = (target.repertoire_items.aggregate(last=Max("position"))["last"] or 0) + 1
    rows = []
    for item in old:
        song = songs_by_id.get(item.song_id)
        key = item.execution_key or item.song.original_key
        row = {"title": item.song.title, "detail": f"Tom: {key or 'A definir'}"}
        if item.song_id in existing:
            reason = "Já existe no repertório de destino; tom e posição preservados."
        elif song is None or not song.is_active or song.pk not in allowed:
            reason = "Música arquivada ou indisponível na biblioteca."
        else:
            candidate = EventSong(event=target, song=song, position=position,
                                  execution_key=item.execution_key, notes="")
            reason = _validate_and_save(candidate, apply)
            if not reason:
                position += 1
                existing.add(song.pk)
        rows.append({**row, "eligible": not reason, "reason": reason})
    return rows


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def event_reuse(request, pk, mode):
    if mode not in ("escala", "repertorio"):
        raise Http404
    with transaction.atomic():
        targets = manageable_events_for(request.user).filter(
            status=Event.Status.SCHEDULED, is_published=False, start_at__gt=timezone.now(),
        ).select_related("team__church")
        if request.method == "POST":
            targets = targets.select_for_update(of=("self",))
        target = get_object_or_404(targets, pk=pk)
        teams = managed_participants(request.user, target)
        if mode == "escala":
            teams = teams.exclude(pk__in=target.guest_team_ids)
        if not teams.exists():
            raise Http404
        sources = source_events(request.user, target, mode, teams)
        data = request.POST if request.method == "POST" else request.GET if "source" in request.GET else None
        form = ReuseSourceForm(data, sources=sources)
        source = None
        rows = []
        applied = False
        if form.is_bound and form.is_valid():
            source = form.cleaned_data["source"]
            applied = request.method == "POST"
            if applied:
                # Keep source membership and repertoire edits serialized as well.
                # Source always predates target, so copy operations lock in a
                # consistent descending-time direction.
                source = get_object_or_404(sources.select_for_update(of=("self",)), pk=source.pk)
            if mode == "escala":
                rows = assignment_rows(source, target, teams, apply=applied)
            else:
                rows = repertoire_rows(source, target, request.user, apply=applied)
        eligible_count = sum(row["eligible"] for row in rows)
        return render(request, "painel/event_reuse.html", {
            "event": target, "source": source, "form": form, "rows": rows,
            "mode": mode, "is_scale": mode == "escala", "applied": applied,
            "eligible_count": eligible_count, "skipped_count": len(rows) - eligible_count,
            "has_sources": sources.exists(),
        })
