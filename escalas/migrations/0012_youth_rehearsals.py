"""One-off schedule correction for the Sede, independent of future program defaults."""
import re
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.db import migrations
from django.db.models import Q
from django.utils import timezone


LOCAL = ZoneInfo("America/Sao_Paulo")
YOUTH = re.compile(r"^culto\s+(geral\s+)?(de|dos)\s+jovens\b", re.I)


def update_rehearsals(apps, schema_editor):
    db = schema_editor.connection.alias
    churches = apps.get_model("igrejas", "Church").objects.using(db)
    events = apps.get_model("escalas", "Event").objects.using(db)
    assignments = apps.get_model("escalas", "EventAssignment").objects.using(db)
    members = apps.get_model("equipe", "TeamMember").objects.using(db)
    audit = apps.get_model("painel", "AuditEntry").objects.using(db)
    now = timezone.now()

    church_ids = [pk for pk, name in churches.filter(is_active=True).values_list("pk", "name")
                  if " ".join(name.casefold().split()) == "ad petrópolis - sede"]
    if len(church_ids) != 1:
        print(f" Youth18: matching_churches={len(church_ids)} updated=0", flush=True)
        return

    candidates = events.filter(
        team__church_id=church_ids[0], status="SCHEDULED", event_type__in=("SERVICE", "SPECIAL"),
        start_at__gt=now,
    ).filter(Q(regular_key__endswith=":youth") | Q(regular_key="", title__icontains="jovens"))
    active = assignments.exclude(status="DECLINED")
    changed = published = custom = correct = conflicts = invalid = 0
    for event in candidates.order_by("pk").select_for_update(of=("self",)):
        start = event.start_at.astimezone(LOCAL)
        if start.weekday() != 5 or (not event.regular_key and not YOUTH.match(event.title.strip())):
            continue
        target = datetime.combine(start.date(), time(18), tzinfo=LOCAL)
        old = event.rehearsal_start_at
        if old == target:
            correct += 1
            continue
        if not now < target < start or (old and old <= now):
            invalid += 1
            continue

        # Only the extra interval can introduce a collision. 18:00 and the
        # service itself are in the same night shift for unavailability.
        prior_arrival = old or start
        if target < prior_arrival:
            people = active.filter(event_id=event.pk).order_by().values("member__user_id")
            links = list(members.filter(user_id__in=people).order_by("pk")
                         .select_for_update(of=("self",)).values_list("pk", flat=True))
            if links and active.filter(
                member_id__in=links, event__status="SCHEDULED", event__end_at__gt=target,
            ).exclude(event_id=event.pk).filter(
                Q(event__start_at__lt=prior_arrival) | Q(event__rehearsal_start_at__lt=prior_arrival)
            ).exists():
                conflicts += 1
                continue

        events.filter(pk=event.pk).update(rehearsal_start_at=target)
        audit.create(
            actor_id=0, actor_name="Sistema · Louvor APP 2.0.27", action="update",
            target_type="escalas.event", target_id=event.pk, references={"team_id": event.team_id},
            changes=[{"field": "rehearsal_start_at", "before": old.isoformat() if old else None,
                      "after": target.isoformat(), "redacted": False}],
        )
        changed += 1
        published += int(event.is_published)
        custom += int(old is not None)
    print(f" Youth18: updated={changed} published={published} custom={custom} "
          f"already={correct} conflicts={conflicts} invalid={invalid}", flush=True)


class Migration(migrations.Migration):
    dependencies = [("escalas", "0011_event_guest_teams"), ("painel", "0001_auditentry")]

    # Rolling back code must not undo a schedule accepted or edited since deployment.
    operations = [migrations.RunPython(update_rehearsals, migrations.RunPython.noop)]
