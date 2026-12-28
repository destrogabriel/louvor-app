"""Read-only coordination tools for published events."""
from urllib.parse import quote

from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from escalas.models import Event, EventAssignment
from escalas.publication import manageable_events_for, managed_participants, valid_assignments
from usuarios.models import MemberContact
from usuarios.whatsapp import valid_whatsapp_number
from .repertoire_views import event_items


FILTERS = (
    ("todos", "Todas", None),
    ("confirmados", "Confirmadas", EventAssignment.Status.CONFIRMED),
    ("pendentes", "Pendentes", EventAssignment.Status.PENDING),
    ("recusados", "Recusadas", EventAssignment.Status.DECLINED),
)


def active_roster_entry(assignment):
    member = assignment.member
    return member.is_active and member.user.is_active and member.team.is_active


def confirmation_panel(assignments, requested_filter):
    """Count assignments, not distinct people; keep historical rows on 'Todas'."""
    active = [assignment for assignment in assignments if active_roster_entry(assignment)]
    counts = {status: 0 for status in EventAssignment.Status.values}
    for assignment in active:
        if assignment.status in counts:
            counts[assignment.status] += 1
    keys = {key: status for key, _, status in FILTERS}
    selected = requested_filter if requested_filter in keys else "todos"
    selected_status = keys[selected]
    recorded = sum(counts.values())
    covered = sum(bool(slot.replaced_by_id) for slot in active if slot.status == EventAssignment.Status.DECLINED)
    total = recorded - covered
    confirmed = counts[EventAssignment.Status.CONFIRMED]
    # Unknown legacy statuses are excluded from the confirmation denominator.
    excluded = len(assignments) - recorded
    return {
        "total": total,
        "covered": covered,
        "confirmed": confirmed,
        "pending": counts[EventAssignment.Status.PENDING],
        "declined": counts[EventAssignment.Status.DECLINED],
        "percentage": (100 * confirmed // total) if total else 0,
        "excluded": excluded,
        "selected": selected,
        "selected_status": selected_status,
        "filters": [
            {"key": key, "label": label, "selected": selected == key,
             "count": total if status is None else counts[status]}
            for key, label, status in FILTERS
        ],
    }


def _line(value):
    # Keep user-controlled text on one line and prevent formatting spoofing.
    return " ".join(str(value or "").split()).translate(str.maketrans("", "", "*_~`"))


def share_message(event, assignments, items, event_url):
    start = timezone.localtime(event.start_at)
    end = timezone.localtime(event.end_at)
    finish = end.strftime("%H:%M") if end.date() == start.date() else end.strftime("%d/%m/%Y às %H:%M")
    lines = [f"🎵 *ESCALA — {_line(event.title)}*", "",
             f"📅 {start:%d/%m/%Y} · {start:%H:%M} às {finish}",
             f"🏠 {_line(event.team.church.name)}"]
    by_team = {}
    for assignment in assignments:
        if not active_roster_entry(assignment) or assignment.status == EventAssignment.Status.DECLINED:
            continue
        by_team.setdefault(assignment.member.team_id, []).append(assignment)
    lines.extend(["", "*ESCALA*"])
    guests = event.guest_team_ids
    for team in event.roster_teams(keep=set(by_team) | guests):
        if not team.is_active:
            continue
        lines.append(f"*{_line(team.name)}*")
        if team.pk in guests:
            lines.append("Equipe convidada")
        for assignment in by_team.get(team.pk, []):
            name = _line(assignment.member.user.get_full_name()) or "Integrante"
            lines.append(f"• {_line(assignment.function.name)}: {name}")
        if team.pk not in guests and not by_team.get(team.pk):
            lines.append("Escala em preparação.")
        lines.append("")
    lines.append("*REPERTÓRIO*")
    for position, item in enumerate(items, 1):
        key = _line(item.execution_key or item.song.original_key) or "A definir"
        lines.append(f"{position}. {_line(item.song.title)} — Tom: {key}")
    if not items:
        lines.append("Repertório em preparação.")
    lines.extend(["", "Confira a programação atualizada e confirme sua participação no Louvor APP:", event_url])
    return "\n".join(lines)


def direct_recipients(actor, event, assignments, event_url, requested_filter):
    """Only active, non-declined assignments of teams this actor manages.

    One link per user even when they have multiple functions or team links.
    Never include phone numbers in the group message or member directory.
    """
    managed_ids = set(managed_participants(actor, event).values_list("pk", flat=True))
    people = {}
    for assignment in assignments:
        if (assignment.member.team_id not in managed_ids or not active_roster_entry(assignment)
                or assignment.status not in (EventAssignment.Status.PENDING, EventAssignment.Status.CONFIRMED)):
            continue
        user = assignment.member.user
        person = people.setdefault(user.pk, {"name": _line(user.get_full_name()) or "Integrante", "roles": [], "pending": False})
        role = _line(assignment.function.name) + " — " + _line(assignment.member.team.name)
        if role not in person["roles"]:
            person["roles"].append(role)
        person["pending"] = person["pending"] or assignment.status == EventAssignment.Status.PENDING
    selected = "pendentes" if requested_filter == "pendentes" else "todos"
    ids = [pk for pk, person in people.items() if selected == "todos" or person["pending"]]
    numbers = dict(MemberContact.objects.filter(user_id__in=ids).values_list("user_id", "whatsapp_number"))
    start = timezone.localtime(event.start_at)
    rows = []
    for pk in ids:
        person = people[pk]
        number = numbers.get(pk, "")
        action = "Confira e confirme sua participação no Louvor APP:" if person["pending"] else "Sua participação está confirmada. Confira a programação no Louvor APP:"
        message = "\n".join([
            f"Olá, {person['name']}!", "", "Você está na escala do ministério:",
            f"{_line(event.title)} · {start:%d/%m/%Y} às {start:%H:%M}",
            *[f"• {role}" for role in person["roles"]], "", action, event_url,
        ])
        url = "https://wa.me/" + number + "?text=" + quote(message, safe="") if valid_whatsapp_number(number) else ""
        person.update({"message": message, "url": url if len(url) <= 7000 else ""})
        rows.append(person)
    rows.sort(key=lambda person: (not person["pending"], person["name"].casefold()))
    return {"rows": rows, "selected": selected, "total": len(people),
            "pending": sum(person["pending"] for person in people.values()),
            "available": sum(bool(person["url"]) for person in rows)}


@never_cache
@login_required
@require_safe
def event_share(request, pk):
    # Being able to read a church's calendar is not permission to export its roster.
    event = get_object_or_404(
        manageable_events_for(request.user).filter(
            is_published=True, status=Event.Status.SCHEDULED,
        ).select_related("team__church").prefetch_related("additional_teams", "guest_teams"),
        pk=pk,
    )
    assignments = list(valid_assignments(event.assignments.all()).select_related(
        "member__user", "member__team", "function",
    ).order_by("function__name", "pk"))
    event_url = request.build_absolute_uri(reverse("painel:event_detail", args=[event.pk]))
    message = share_message(
        event, assignments, list(event_items(event)),
        event_url,
    )
    whatsapp_url = "https://wa.me/?text=" + quote(message, safe="")
    # Avoid oversized deep links. The full text is always available for copying.
    response = render(request, "painel/event_share.html", {
        "event": event, "share_message": message,
        "direct": direct_recipients(request.user, event, assignments, event_url, request.GET.get("destinatarios")),
        "whatsapp_url": whatsapp_url if len(whatsapp_url) <= 7000 else "",
    })
    response["Referrer-Policy"] = "no-referrer"
    return response
