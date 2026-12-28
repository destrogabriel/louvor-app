"""Exercise the one-time rehearsal change on old, already published schedules."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from importlib import import_module
from io import StringIO
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from igrejas.models import Church
from painel.models import AuditEntry
from .models import Event, EventAssignment


migration = import_module("escalas.migrations.0012_youth_rehearsals")


class YouthRehearsalTests(TestCase):
    def setUp(self):
        church = Church.objects.create(name="AD Petrópolis - Sede")
        self.team = Team.objects.create(church=church, name="Louvor")
        self.base = Team.objects.create(church=church, name="Base Y")
        self.user = get_user_model().objects.create_user(username="participante")
        self.member = TeamMember.objects.create(team=self.team, user=self.user)
        self.role = MinistryFunction.objects.create(name="Voz", category="VOCAL")
        self.member.functions.add(self.role)
        today = timezone.localdate()
        day = today + timedelta(days=(5 - today.weekday()) % 7 + 7)
        self.start = datetime.combine(day, datetime.min.time(), tzinfo=migration.LOCAL).replace(hour=19)
        self.target = self.start - timedelta(hours=1)

    def service(self, **fields):
        data = dict(team=self.team, start_at=self.start, end_at=self.start + timedelta(hours=2),
                    event_type="SERVICE", title="Culto Geral de Jovens", is_published=True)
        return Event.objects.create(**{**data, **fields})

    def migrate(self):
        with redirect_stdout(StringIO()) as output:
            migration.update_rehearsals(apps, SimpleNamespace(connection=connection))
        return output.getvalue()

    def test_published_keeps_roster_guest_time_and_visibility(self):
        event = self.service(regular_key=f"{self.start.date()}:youth", title="Jovens da Sede")
        event.additional_teams.add(self.base)
        event.guest_teams.add(self.base)
        slot = EventAssignment.objects.create(event=event, member=self.member, function=self.role, status="CONFIRMED")
        self.assertIn("updated=1 published=1", self.migrate())
        self.assertIn("already=1", self.migrate())
        event.refresh_from_db()
        self.assertTrue(event.is_published)
        self.assertEqual(event.arrival_at, self.target)
        self.assertEqual(event.start_at, self.start)
        self.assertEqual(event.guest_team_ids, {self.base.pk})
        self.assertEqual(event.assignments.get(status="CONFIRMED").pk, slot.pk)
        self.assertEqual(AuditEntry.objects.get(target_id=event.pk).changes[0]["after"], self.target.isoformat())
        self.client.force_login(self.user)
        page = self.client.get(reverse("painel:calendar_view"),
                               {"mes": f"{self.start:%Y-%m}", "dia": self.start.date()})
        self.assertContains(page, "Ensaio: 18:00")
        self.assertContains(page, "calendar-event-bar youth")
        self.assertContains(page, "calendar-dot youth", count=2)

    def test_drafts_manual_services_and_existing_rehearsals(self):
        old = self.start - timedelta(minutes=30)
        draft = self.service(is_published=False, title="Culto dos Jovens", rehearsal_start_at=old)
        manual = self.service(event_type="SPECIAL", title="Culto de Jovens")
        self.service(rehearsal_start_at=self.target)
        self.assertIn("updated=2 published=1 custom=1 already=1", self.migrate())
        for event in (draft, manual):
            event.refresh_from_db()
            self.assertEqual(event.rehearsal_start_at, self.target)
        self.assertFalse(draft.is_published)
        before = AuditEntry.objects.get(target_id=draft.pk).changes[0]["before"]
        self.assertEqual(datetime.fromisoformat(before), old)

    def test_ignores_history_invalid_times_other_churches_and_unrelated_events(self):
        self.service(team=Team.objects.create(church=Church.objects.create(name="Outra igreja"), name="Louvor"))
        self.service(status="CANCELLED")
        self.service(start_at=self.start-timedelta(days=28), end_at=self.start-timedelta(days=28, hours=-2))
        self.service(start_at=self.target)
        self.service(start_at=self.start-timedelta(days=1))
        self.service(regular_key=f"{self.start.date()}:evening")
        self.service(title="Culto de missões")
        self.service(title="Reunião após o culto de jovens")
        self.service(event_type="REHEARSAL")
        self.assertIn("invalid=1", self.migrate())
        self.assertFalse(Event.objects.exclude(rehearsal_start_at=None).exists())
        self.assertFalse(AuditEntry.objects.exists())

    def test_other_membership_overlap_decline_and_exact_boundary(self):
        event = self.service()
        EventAssignment.objects.create(event=event, member=self.member, function=self.role)
        base_member = TeamMember.objects.create(team=self.base, user=self.user)
        earlier = self.service(team=self.base, title="Outro evento", start_at=self.target-timedelta(hours=1),
                               end_at=self.target+timedelta(minutes=5))
        slot = EventAssignment.objects.create(event=earlier, member=base_member, function=self.role)
        self.assertIn("conflicts=1", self.migrate())
        event.refresh_from_db()
        self.assertIsNone(event.rehearsal_start_at)
        earlier.end_at = self.target
        earlier.save()
        self.assertIn("updated=1", self.migrate())
        event.refresh_from_db()
        self.assertEqual(event.arrival_at, self.target)
        earlier.end_at += timedelta(minutes=5)
        earlier.save()
        slot.status = "DECLINED"
        slot.save()
        event.rehearsal_start_at = None
        event.save()
        self.assertIn("updated=1", self.migrate())
