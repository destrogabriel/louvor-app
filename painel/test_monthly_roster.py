"""Monthly roster permission, preview and write regression tests."""
from datetime import datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import urlencode
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from notificacoes.models import EventUpdateNotice


class MonthlyRosterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        church = Church.objects.create(name="Igreja mensal")
        foreign = Church.objects.create(name="Igreja externa mensal")
        cls.team = Team.objects.create(church=church, name="Louvor")
        cls.extra = Team.objects.create(church=church, name="Vocal")
        cls.foreign = Team.objects.create(church=foreign, name="Externa")
        users = get_user_model().objects
        cls.leader = users.create_user(username="month_leader")
        cls.foreign_leader = users.create_user(username="month_foreign")
        cls.admin = users.create_superuser(username="month_admin", password="test-only")
        TeamMember.objects.create(team=cls.team, user=cls.leader, access_level="LEADER")
        TeamMember.objects.create(team=cls.foreign, user=cls.foreign_leader, access_level="LEADER")
        cls.drums = MinistryFunction.objects.create(name="Bateria mensal", category="INSTRUMENT")
        cls.keys = MinistryFunction.objects.create(name="Teclado mensal", category="INSTRUMENT")
        cls.ana = TeamMember.objects.create(team=cls.team, user=users.create_user(username="month_ana", first_name="Ana"))
        cls.bruno = TeamMember.objects.create(team=cls.team, user=users.create_user(username="month_bruno", first_name="Bruno"))
        cls.ana.functions.add(cls.drums, cls.keys)
        cls.bruno.functions.add(cls.drums)
        cls.ana_extra = TeamMember.objects.create(team=cls.extra, user=cls.ana.user)
        day = timezone.localdate().replace(day=1)
        cls.month = (day + timedelta(days=32)).replace(day=1)
        cls.start = timezone.make_aware(datetime.combine(cls.month, time(12)))
        cls.events = [cls.make_event(cls.start + timedelta(days=i*7), title=f"Culto {i+1}") for i in range(3)]

    @classmethod
    def make_event(cls, start, team=None, **kwargs):
        return Event.objects.create(team=team or cls.team, title=kwargs.pop("title", "Outro culto"),
                                    event_type="SERVICE", start_at=start, end_at=start+timedelta(hours=2), **kwargs)

    def setUp(self):
        self.client.force_login(self.leader)

    def url(self, team=None, month=None):
        return reverse("painel:monthly_roster") + "?" + urlencode({
            "team": (team or self.team).pk, "month": (month or self.month).strftime("%Y-%m"),
        })

    def preview(self, events=None, quotas=None, **kwargs):
        events = self.events if events is None else events
        quotas = [(self.drums, 1)] if quotas is None else quotas
        return self.client.post(self.url(**kwargs), {"action": "preview", "events": [event.pk for event in events],
                                                  **{f"role_{fn.pk}": count for fn, count in quotas}})

    def apply(self, response, **kwargs):
        return self.client.post(self.url(**kwargs), {"action": "apply", "token": response.context["token"]})

    def rows(self, response):
        return [(item["event"].pk, row["member"].pk, row["function"].pk)
                for item in response.context["result"]["events"] for row in item["plan"]["rows"]]

    def test_entry_point_scope_and_preview_no_writes(self):
        agenda = self.client.get(reverse("painel:calendar_view"), {"modo": "gerenciar"})
        self.assertContains(agenda, reverse("painel:monthly_roster"))
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(set(response.context["form"].fields["events"].queryset), set(self.events))
        preview = self.preview()
        self.assertTrue(preview.context["token"])
        self.assertFalse(EventAssignment.objects.exists())
        self.assertEqual(preview.context["result"]["additions"], 3)

    def test_chronological_rotation_includes_projected_workload(self):
        response = self.preview(events=list(reversed(self.events)))
        self.assertEqual(self.rows(response), [(event.pk, member.pk, self.drums.pk)
                         for event, member in zip(self.events, [self.ana, self.bruno, self.ana])])

    def test_overlap_with_another_projected_event_is_blocked(self):
        overlap = self.make_event(self.start + timedelta(minutes=15))
        response = self.preview(events=[self.events[0], overlap], quotas=[(self.drums, 2)])
        self.assertEqual(response.context["result"]["additions"], 2)
        self.assertEqual(response.context["result"]["missing"], 2)
        self.assertEqual({row[0] for row in self.rows(response)}, {self.events[0].pk})
        self.assertEqual(self.apply(response).status_code, 302)
        self.assertFalse(overlap.assignments.exists())

    def test_existing_overlap_and_recurring_unavailability_across_memberships(self):
        first, second, _ = self.events
        for event in (first, second):
            day = timezone.localtime(event.start_at).date()
            Unavailability.objects.create(member=self.ana_extra, start_date=day, end_date=day, series_id=uuid4())
        conflict = self.make_event(first.start_at + timedelta(minutes=15), team=self.extra)
        extra_link = TeamMember.objects.create(team=self.extra, user=self.bruno.user)
        extra_link.functions.add(self.drums)
        EventAssignment.objects.create(event=conflict, member=extra_link, function=self.drums)
        response = self.preview(events=[first, second])
        self.assertEqual(self.rows(response), [(second.pk, self.bruno.pk, self.drums.pk)])
        self.assertEqual(response.context["result"]["missing"], 1)

    def test_preserves_existing_assignments_and_uses_them_for_balance(self):
        first, second, _ = self.events
        existing = EventAssignment.objects.create(event=first, member=self.ana, function=self.drums,
                                                   status="CONFIRMED", notes="Manter")
        response = self.preview(events=[first, second])
        self.assertEqual(self.rows(response), [(second.pk, self.bruno.pk, self.drums.pk)])
        self.assertEqual(self.apply(response).status_code, 302)
        existing.refresh_from_db()
        self.assertEqual((existing.status, existing.notes), ("CONFIRMED", "Manter"))
        self.assertEqual(first.assignments.count(), 1)

    def test_existing_and_projected_roles_in_one_event_count_once(self):
        from escalas.smart_roster import plan_roster
        first, second, _ = self.events
        technical = MinistryFunction.objects.create(name="Som mensal", category="TECHNICAL")
        self.ana.functions.add(technical)
        EventAssignment.objects.create(event=first, member=self.ana, function=technical)
        # Each person has one earlier event; Ana's is the older participation.
        # Projecting an additional role for Ana in that SAME event must not
        # double-count it and change the least-used candidate.
        later = self.make_event(first.start_at+timedelta(days=1))
        EventAssignment.objects.create(event=later, member=self.bruno, function=self.drums)
        result = plan_roster(second, self.team, [self.drums], {self.drums.pk: 1},
                             projected=[(first, {self.ana.user_id})])
        self.assertEqual([row["member"].pk for row in result["rows"]], [self.ana.pk])

    def test_standard_voice_defaults_and_exact_qualifications_in_batch(self):
        tenor = MinistryFunction.objects.create(name="Tenor", category="VOCAL")
        soprano = MinistryFunction.objects.create(name="Soprano", category="VOCAL")
        alto = MinistryFunction.objects.create(name="Contralto", category="VOCAL")
        minister = MinistryFunction.objects.create(name="Ministro de louvor", category="MINISTRY")
        generic = MinistryFunction.objects.create(name="Vocal genérico mensal", category="VOCAL")
        self.ana.functions.add(tenor, soprano)
        self.bruno.functions.add(tenor, generic)
        third = TeamMember.objects.create(team=self.team, user=get_user_model().objects.create_user(username="month_minister"))
        third.functions.add(minister)
        response = self.client.get(self.url())
        for fn in (tenor, soprano, alto, minister):
            self.assertEqual(response.context["form"].fields[f"role_{fn.pk}"].initial, 1)
        self.assertIsNone(response.context["form"].fields[f"role_{generic.pk}"].initial)
        preview = self.preview(quotas=[(fn, 1) for fn in (tenor, soprano, alto, minister)])
        self.assertEqual(preview.context["result"]["missing"], 3)
        for event in self.events:
            self.assertEqual({(member, role) for pk, member, role in self.rows(preview) if pk == event.pk},
                             {(self.bruno.pk, tenor.pk), (self.ana.pk, soprano.pk), (third.pk, minister.pk)})

    def test_only_selected_events_are_written_and_not_published(self):
        response = self.preview(events=self.events[:2])
        result = self.apply(response)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(EventAssignment.objects.count(), 2)
        self.assertFalse(self.events[2].assignments.exists())
        self.assertFalse(Event.objects.filter(pk__in=[e.pk for e in self.events], is_published=True).exists())
        self.assertEqual(set(EventAssignment.objects.values_list("status", flat=True)), {"PENDING"})
        self.assertFalse(EventUpdateNotice.objects.exists())
        replay = self.apply(response)
        self.assertEqual(replay.status_code, 200)
        self.assertFalse(replay.context.get("token"))
        self.assertEqual(EventAssignment.objects.count(), 2)

    def test_stale_preview_never_applies_new_candidates_silently(self):
        response = self.preview()
        day = timezone.localtime(self.events[0].start_at).date()
        Unavailability.objects.create(member=self.ana, start_date=day, end_date=day)
        stale = self.apply(response)
        self.assertContains(stale, "Confira a nova sugestão")
        self.assertFalse(EventAssignment.objects.exists())
        self.assertTrue(stale.context["token"])
        self.assertEqual(self.apply(stale).status_code, 302)
        self.assertEqual(self.events[0].assignments.get().member_id, self.bruno.pk)

    def test_published_cancelled_and_outside_month_not_selectable(self):
        bad = [self.make_event(self.start, is_published=True), self.make_event(self.start, status="CANCELLED"),
               self.make_event(self.start+timedelta(days=35)), self.make_event(timezone.now()-timedelta(days=2))]
        for event in bad:
            response = self.preview(events=[event])
            self.assertIn("events", response.context["form"].errors)
            self.assertFalse(response.context.get("token"))
        self.assertFalse(EventAssignment.objects.exists())

    def test_event_published_after_preview_invalidates_entire_batch(self):
        response = self.preview()
        Event.objects.filter(pk=self.events[1].pk).update(is_published=True)
        stale = self.apply(response)
        self.assertContains(stale, "Os eventos ou funções selecionados mudaram")
        self.assertFalse(EventAssignment.objects.exists())

    def test_team_permissions_and_additional_team_event(self):
        extra_event = self.make_event(self.start, team=self.extra)
        extra_event.additional_teams.add(self.team)
        foreign = self.make_event(self.start, team=self.foreign)
        allowed = self.preview(events=[extra_event])
        self.assertEqual(allowed.context["result"]["additions"], 1)
        response = self.preview(events=[foreign])
        self.assertIn("events", response.context["form"].errors)
        self.client.force_login(self.bruno.user)
        self.assertEqual(self.client.get(self.url()).status_code, 403)
        self.client.force_login(self.foreign_leader)
        invalid = self.client.get(self.url())
        self.assertTrue(invalid.context["scope"].errors)
        self.assertNotContains(invalid, "Culto 1")
        self.assertFalse(EventAssignment.objects.exists())

    def test_signed_preview_cannot_be_replayed_by_different_user_or_month(self):
        response = self.preview()
        token = response.context["token"]
        self.assertEqual(self.client.post(self.url(), {"action": "apply", "token": token+"x"}).status_code, 400)
        self.assertEqual(self.apply(response, month=self.month+timedelta(days=35)).status_code, 400)
        self.client.force_login(self.admin)
        self.assertEqual(self.apply(response).status_code, 400)
        self.client.force_login(self.leader)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.leader)
        self.assertEqual(csrf.post(self.url(), {"action": "apply", "token": token}).status_code, 403)
        self.assertFalse(EventAssignment.objects.exists())

    def test_atomic_rollback_when_later_event_is_invalid(self):
        response = self.preview()
        original = EventAssignment.full_clean
        def fail_later(instance, *args, **kwargs):
            if instance.event_id == self.events[1].pk:
                raise ValidationError("Conflito")
            return original(instance, *args, **kwargs)
        with patch.object(EventAssignment, "full_clean", fail_later):
            result = self.apply(response)
        self.assertContains(result, "Nenhuma escalação foi adicionada")
        self.assertFalse(EventAssignment.objects.exists())

    def test_empty_and_excessive_batch_are_invalid(self):
        response = self.preview(events=[])
        self.assertIn("events", response.context["form"].errors)
        self.assertTrue(self.preview(quotas=[]).context["form"].errors)
        extra = [self.make_event(self.start+timedelta(hours=i)) for i in range(20)]
        response = self.preview(events=self.events+extra)
        self.assertContains(response, "Selecione até 20 eventos")
        response = self.preview(events=extra, quotas=[(self.drums, 20), (self.keys, 20)])
        self.assertContains(response, "Informe até 500 vagas")
        self.assertFalse(EventAssignment.objects.exists())

    def test_fresh_same_day_candidate_overrides_lower_historical_workload(self):
        first = self.events[0]
        evening = self.make_event(first.start_at + timedelta(hours=6))
        EventAssignment.objects.create(event=first, member=self.ana, function=self.drums)
        # Bruno has a higher previous workload, but has not served today.
        for n in (2, 4, 6):
            earlier = self.make_event(first.start_at - timedelta(days=n))
            EventAssignment.objects.create(event=earlier, member=self.bruno, function=self.drums)
        result = self.preview(events=[evening])
        self.assertEqual(self.rows(result), [(evening.pk, self.bruno.pk, self.drums.pk)])

    def test_lone_multi_instrumentalist_alternates_in_one_preview(self):
        self.bruno.functions.clear()
        quotas = [(self.drums, 1), (self.keys, 1)]
        preview = self.preview(quotas=quotas)
        roles = [fn for event, member, fn in self.rows(preview)]
        self.assertEqual(roles, [self.drums.pk, self.keys.pk, self.drums.pk])
        self.assertEqual(self.rows(preview), self.rows(self.preview(quotas=quotas)))
        self.assertEqual(self.apply(preview).status_code, 302)
        self.assertEqual(EventAssignment.objects.count(), 3)

    def test_guest_marker_invalidates_open_team_batch_and_single_preview(self):
        event = self.events[0]
        batch = self.preview()
        url = reverse("painel:smart_roster", args=[event.pk, self.team.pk])
        single = self.client.post(url, {"action":"preview", f"role_{self.drums.pk}": 1})
        self.assertTrue(single.context["token"])
        event.guest_teams.add(self.team)
        self.assertTrue(self.apply(batch).context["error"])
        self.assertEqual(self.client.post(url, {"action":"apply", "token":single.context["token"]}).status_code, 302)
        self.assertFalse(EventAssignment.objects.exists())
        self.assertNotContains(self.client.get(reverse("painel:event_detail", args=[event.pk])), url)
        page = self.client.get(self.url())
        self.assertSetEqual(set(page.context["form"].fields["events"].queryset), set(self.events[1:]))
        self.assertTrue(self.preview([event]).context["form"].errors)
        self.assertEqual(self.apply(self.preview(self.events[1:])).status_code, 302)
        self.assertFalse(event.assignments.exists())
        self.assertEqual(EventAssignment.objects.count(), 2)
