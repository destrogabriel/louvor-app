"""Draft roster regression tests; run with config.test_settings."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from notificacoes.models import EventUpdateNotice


class SmartRosterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        church = Church.objects.create(name="Igreja escala inteligente")
        foreign = Church.objects.create(name="Igreja externa")
        cls.team = Team.objects.create(church=church, name="Louvor")
        cls.extra = Team.objects.create(church=church, name="Vocal")
        cls.foreign = Team.objects.create(church=foreign, name="Externa")
        cls.unrelated = Team.objects.create(church=church, name="Outra equipe")
        users = get_user_model().objects
        cls.leader = users.create_user(username="smart_leader")
        cls.extra_leader = users.create_user(username="smart_extra_leader")
        cls.foreign_leader = users.create_user(username="smart_foreign_leader")
        cls.admin = users.create_superuser(username="smart_admin", password="test-only")
        for user, team in ((cls.leader, cls.team), (cls.extra_leader, cls.extra), (cls.foreign_leader, cls.foreign)):
            TeamMember.objects.create(user=user, team=team, access_level=TeamMember.AccessLevel.LEADER)
        cls.drums = MinistryFunction.objects.create(name="Bateria", category=MinistryFunction.Category.INSTRUMENT)
        cls.keys = MinistryFunction.objects.create(name="Teclado", category=MinistryFunction.Category.INSTRUMENT)
        cls.voice = MinistryFunction.objects.create(name="Vocal", category=MinistryFunction.Category.VOCAL)
        cls.ministry = MinistryFunction.objects.create(name="Ministração", category=MinistryFunction.Category.MINISTRY)
        cls.technical = MinistryFunction.objects.create(name="Som", category=MinistryFunction.Category.TECHNICAL)
        cls.inactive_function = MinistryFunction.objects.create(name="Antiga", category=MinistryFunction.Category.OTHER, is_active=False)

        def member(username, functions, team=cls.team, **kwargs):
            link = TeamMember.objects.create(user=users.create_user(username=username, first_name=username), team=team, **kwargs)
            link.functions.add(*functions)
            return link
        cls.ana = member("Ana", [cls.drums, cls.keys, cls.voice, cls.ministry, cls.technical, cls.inactive_function])
        cls.bruno = member("Bruno", [cls.drums, cls.technical])
        cls.caio = member("Caio", [cls.drums], is_active=False)
        cls.dora = member("Dora", [cls.drums], is_active=False, removed_at=timezone.now())
        cls.eva = member("Eva", [cls.drums], team=cls.extra)
        cls.other_member = member("PessoaExterna", [cls.drums], team=cls.foreign)
        cls.ana_extra = TeamMember.objects.create(user=cls.ana.user, team=cls.extra)
        cls.ana_extra.functions.add(cls.drums, cls.voice)
        cls.start = timezone.now() + timedelta(days=7)
        cls.event = Event.objects.create(team=cls.team, title="Culto futuro", event_type="SERVICE", start_at=cls.start, end_at=cls.start + timedelta(hours=2))
        cls.event.additional_teams.add(cls.extra)

    def setUp(self):
        self.client.force_login(self.leader)

    def url(self, team=None, event=None):
        return reverse("painel:smart_roster", args=[(event or self.event).pk, (team or self.team).pk])

    def preview(self, pairs=None, **kwargs):
        if pairs is None:
            pairs = [(self.drums, 1)]
        return self.client.post(self.url(**kwargs), {"action": "preview", **{f"role_{fn.pk}": amount for fn, amount in pairs}})

    def apply(self, response, **kwargs):
        return self.client.post(self.url(**kwargs), {"action": "apply", "token": response.context["token"]})

    def rows(self, response):
        return {(row["member"].pk, row["function"].pk) for row in response.context["plan"]["rows"]}

    def event_at(self, start, team=None, **kwargs):
        return Event.objects.create(team=team or self.team, title="Outro culto", event_type="SERVICE", start_at=start, end_at=start + timedelta(hours=2), **kwargs)

    def test_entry_point_and_preview_do_not_write(self):
        detail = self.client.get(reverse("painel:event_detail", args=[self.event.pk]))
        self.assertContains(detail, self.url())
        self.assertNotContains(detail, self.url(team=self.extra))
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertNotIn(f"role_{self.inactive_function.pk}", response.context["form"].fields)
        preview = self.preview()
        self.assertEqual(preview.status_code, 200)
        self.assertTrue(preview.context["token"])
        self.assertEqual(self.rows(preview), {(self.ana.pk, self.drums.pk)})
        self.assertFalse(self.event.assignments.exists())

    def test_permissions_and_other_team_scope(self):
        for user in (self.bruno.user, self.foreign_leader):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url()).status_code, 404)
            self.assertEqual(self.preview().status_code, 404)
        self.client.force_login(self.extra_leader)
        self.assertEqual(self.client.get(self.url()).status_code, 404)
        r = self.preview(team=self.extra)
        self.assertTrue(all(row["member"].team_id == self.extra.pk for row in r.context["plan"]["rows"]))
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url(team=self.unrelated)).status_code, 404)
        self.assertEqual(self.client.get(self.url(team=self.foreign)).status_code, 404)
        self.assertEqual(self.client.get(self.url(team=self.extra)).status_code, 200)

    def test_published_cancelled_past_events_rejected(self):
        published = self.event_at(self.start, is_published=True)
        cancelled = self.event_at(self.start, status=Event.Status.CANCELLED)
        past = self.event_at(timezone.now()-timedelta(days=1))
        for event in (published, cancelled, past):
            self.assertEqual(self.client.get(self.url(event=event)).status_code, 404)
            self.assertEqual(self.preview(event=event).status_code, 404)
        self.assertNotContains(self.client.get(reverse("painel:event_detail", args=[published.pk])), self.url(event=published))

    def test_matching_and_partial_gaps(self):
        r = self.preview([(self.drums, 2), (self.keys, 1)])
        self.assertEqual(len(self.rows(r)), 2)
        self.assertEqual(r.context["plan"]["missing"], 1)
        self.assertEqual({member for member, _ in self.rows(r)}, {self.ana.pk, self.bruno.pk})
        r = self.preview([(self.drums, 1), (self.keys, 1)])
        self.assertEqual(self.rows(r), {(self.bruno.pk, self.drums.pk), (self.ana.pk, self.keys.pk)})
        self.assertEqual(r.context["plan"]["missing"], 0)

    def test_role_groups_respected_and_multiple_categories_allowed(self):
        r = self.preview([(self.keys, 1), (self.voice, 1), (self.ministry, 1), (self.technical, 1)])
        rows = self.rows(r)
        self.assertIn((self.ana.pk, self.keys.pk), rows)
        self.assertEqual(sum(fn in (self.voice.pk, self.ministry.pk) for _, fn in rows), 1)
        self.assertEqual(sum(fn == self.technical.pk for _, fn in rows), 1)
        self.assertEqual(r.context["plan"]["missing"], 1)
        self.assertEqual(self.apply(r).status_code, 302)
        self.assertEqual(self.event.assignments.count(), 3)
        for assignment in self.event.assignments.all():
            assignment.full_clean()

    def test_unavailability_across_memberships_and_overlapping_drafts(self):
        day = timezone.localtime(self.event.start_at).date()
        Unavailability.objects.create(member=self.ana_extra, start_date=day, end_date=day)
        other = self.event_at(self.start+timedelta(minutes=10))
        EventAssignment.objects.create(event=other, member=self.bruno, function=self.drums)
        r = self.preview([(self.drums, 2)])
        self.assertEqual(self.rows(r), set())
        self.assertEqual(r.context["plan"]["missing"], 2)
        self.assertIsNone(r.context["token"])
        self.assertNotContains(r, "PessoaExterna")

    def test_inactive_user_and_removed_links_excluded(self):
        self.ana.user.is_active = False
        self.ana.user.save(update_fields=["is_active"])
        r = self.preview([(self.drums, 4)])
        self.assertEqual(self.rows(r), {(self.bruno.pk, self.drums.pk)})
        self.assertEqual(r.context["plan"]["missing"], 3)

    def test_recent_load_balancing_counts_distinct_events(self):
        older = self.event_at(self.start - timedelta(days=20), is_published=True)
        EventAssignment.objects.create(event=older, member=self.ana, function=self.keys, status="CONFIRMED")
        EventAssignment.objects.create(event=older, member=self.ana, function=self.voice, status="CONFIRMED")
        old = self.event_at(self.start - timedelta(days=100), is_published=True)
        EventAssignment.objects.create(event=old, member=self.bruno, function=self.drums)
        declined = self.event_at(self.start - timedelta(days=10), is_published=True)
        EventAssignment.objects.create(event=declined, member=self.bruno, function=self.drums, status="DECLINED")
        cancelled = self.event_at(self.start - timedelta(days=5), status=Event.Status.CANCELLED)
        EventAssignment.objects.create(event=cancelled, member=self.bruno, function=self.drums)
        self.assertEqual(self.rows(self.preview()), {(self.bruno.pk, self.drums.pk)})
        for days in (12, 15):
            prior = self.event_at(self.start - timedelta(days=days), is_published=True)
            EventAssignment.objects.create(event=prior, member=self.bruno, function=self.drums)
        # Ana's two roles at the same event count as one participation, not two.
        self.assertEqual(self.rows(self.preview()), {(self.ana.pk, self.drums.pk)})

    def test_existing_assignment_is_preserved_and_counts_toward_total(self):
        existing = EventAssignment.objects.create(event=self.event, member=self.bruno, function=self.drums, notes="Manter", status="CONFIRMED")
        r = self.preview([(self.drums, 2)])
        self.assertEqual(self.rows(r), {(self.ana.pk, self.drums.pk)})
        self.assertEqual(r.context["plan"]["summary"][0]["existing"], 1)
        self.assertEqual(self.apply(r).status_code, 302)
        existing.refresh_from_db()
        self.assertEqual(existing.notes, "Manter")
        self.assertEqual(existing.status, "CONFIRMED")
        self.assertEqual(self.event.assignments.count(), 2)
        self.assertFalse(self.rows(self.preview([(self.drums, 1)])))

    def test_other_membership_exclusive_role_and_decline(self):
        existing = EventAssignment.objects.create(event=self.event, member=self.ana_extra, function=self.drums)
        self.assertFalse(self.rows(self.preview([(self.keys, 1)])))
        existing.status = "DECLINED"
        existing.save(update_fields=["status"])
        r = self.preview([(self.keys, 1), (self.drums, 1)])
        self.assertEqual(self.rows(r), {(self.ana.pk, self.keys.pk), (self.bruno.pk, self.drums.pk)})

    def test_apply_is_pending_draft_and_repeat_safe(self):
        r = self.preview()
        self.assertEqual(self.apply(r).status_code, 302)
        assignment = self.event.assignments.get()
        self.assertEqual(assignment.member_id, self.ana.pk)
        self.assertEqual(assignment.status, "PENDING")
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_published)
        self.assertFalse(EventUpdateNotice.objects.filter(event=self.event).exists())
        replay = self.apply(r)
        self.assertEqual(replay.status_code, 200)
        self.assertIsNone(replay.context["token"])
        self.assertEqual(self.event.assignments.count(), 1)

    def test_changed_availability_requires_new_review(self):
        r = self.preview()
        day = timezone.localtime(self.event.start_at).date()
        Unavailability.objects.create(member=self.ana, start_date=day, end_date=day)
        stale = self.apply(r)
        self.assertContains(stale, "Confira a nova sugestão")
        self.assertFalse(self.event.assignments.exists())
        self.assertEqual(self.rows(stale), {(self.bruno.pk, self.drums.pk)})
        self.assertEqual(self.apply(stale).status_code, 302)
        self.assertEqual(self.event.assignments.get().member_id, self.bruno.pk)

    def test_changed_event_and_permissions_rechecked(self):
        r = self.preview()
        Event.objects.filter(pk=self.event.pk).update(is_published=True)
        self.assertEqual(self.apply(r).status_code, 404)
        self.assertFalse(self.event.assignments.exists())
        Event.objects.filter(pk=self.event.pk).update(is_published=False)
        TeamMember.objects.filter(team=self.team, user=self.leader).update(access_level="MEMBER")
        self.assertEqual(self.apply(r).status_code, 404)

    def test_tokens_are_scoped_signed_and_csrf_required(self):
        r = self.preview()
        self.assertEqual(self.client.post(self.url(), {"action": "apply", "token": r.context["token"]+"x"}).status_code, 400)
        self.client.force_login(self.admin)
        self.assertEqual(self.apply(r).status_code, 400)
        self.client.force_login(self.leader)
        checked = Client(enforce_csrf_checks=True)
        checked.force_login(self.leader)
        self.assertEqual(checked.post(self.url(), {"action": "apply", "token": r.context["token"]}).status_code, 403)
        self.assertFalse(self.event.assignments.exists())

    def test_invalid_quantities_and_no_functions(self):
        for pairs in ([], [(self.drums, -1)], [(self.drums, 21)], [(self.inactive_function, 1)]):
            r = self.preview(pairs)
            self.assertTrue(r.context["form"].errors)
            self.assertIsNone(r.context["token"])
        self.assertFalse(self.event.assignments.exists())
        TeamMember.functions.through.objects.filter(teammember__team=self.team).delete()
        empty = self.client.get(self.url())
        self.assertFalse(empty.context["has_functions"])
        self.assertContains(empty, "Nenhuma função ativa")

    def test_atomic_rollback_when_validation_fails(self):
        r = self.preview([(self.drums, 1), (self.keys, 1)])
        original = EventAssignment.full_clean
        def fail_second(instance, *args, **kwargs):
            if instance.event.assignments.exists():
                raise ValidationError("Conflito durante a aplicação")
            return original(instance, *args, **kwargs)
        with patch.object(EventAssignment, "full_clean", fail_second):
            response = self.apply(r)
        self.assertContains(response, "Nenhuma escalação foi adicionada")
        self.assertFalse(self.event.assignments.exists())

    def test_standard_vocal_formation_defaults_and_exact_qualifications(self):
        tenor = MinistryFunction.objects.create(name="Tenor", category="VOCAL")
        soprano = MinistryFunction.objects.create(name="Soprano", category="VOCAL")
        contralto = MinistryFunction.objects.create(name="Contralto", category="VOCAL")
        minister = MinistryFunction.objects.create(name="Ministro de louvor", category="MINISTRY")
        # Ana is versatile, but cannot occupy two vocal/ministry slots.
        self.ana.functions.add(tenor, soprano)
        self.bruno.functions.add(tenor)
        users = get_user_model().objects
        alto = TeamMember.objects.create(team=self.team, user=users.create_user(username="smart_alto"))
        alto.functions.add(contralto)
        lead = TeamMember.objects.create(team=self.team, user=users.create_user(username="smart_minister"))
        lead.functions.add(minister)
        form = self.client.get(self.url()).context["form"]
        self.assertTrue(all(form.fields[f"role_{fn.pk}"].initial == 1 for fn in (tenor, soprano, contralto, minister)))
        self.assertIsNone(form.fields[f"role_{self.voice.pk}"].initial)
        response = self.preview([(fn, 1) for fn in (tenor, soprano, contralto, minister)])
        self.assertEqual(self.rows(response), {(self.bruno.pk, tenor.pk), (self.ana.pk, soprano.pk), (alto.pk, contralto.pk), (lead.pk, minister.pk)})
        self.assertEqual(response.context["plan"]["missing"], 0)
        self.assertEqual(self.apply(response).status_code, 302)
        self.assertEqual(self.event.assignments.count(), 4)

    def test_missing_voice_not_filled_by_generic_vocal(self):
        tenor = MinistryFunction.objects.create(name="Tenor", category="VOCAL")
        soprano = MinistryFunction.objects.create(name="Soprano", category="VOCAL")
        self.ana.functions.add(tenor)
        response = self.client.get(self.url())
        self.assertEqual(response.context["form"].fields[f"role_{soprano.pk}"].initial, 1)
        self.assertIn("Contralto", response.context["missing_standard_roles"])
        result = self.preview([(tenor, 1), (soprano, 1)])
        self.assertEqual(self.rows(result), {(self.ana.pk, tenor.pk)})
        self.assertEqual(result.context["plan"]["missing"], 1)

    def test_instrument_only_team_does_not_get_voice_defaults(self):
        MinistryFunction.objects.create(name="Tenor", category="VOCAL")
        self.ana.functions.remove(self.voice, self.ministry)
        response = self.client.get(self.url())
        self.assertFalse(response.context["standard_roles"])
        self.assertFalse(response.context["missing_standard_roles"])
        self.assertIsNone(response.context["form"].fields[f"role_{self.drums.pk}"].initial)

    def test_instrument_history_only_counts_valid_recent_participation(self):
        self.bruno.functions.clear()
        for days, role, status, cancelled in (
            (10, self.drums, "CONFIRMED", False), (8, self.keys, "DECLINED", False),
            (3, self.keys, "PENDING", True), (95, self.keys, "CONFIRMED", False),
        ):
            past = self.event_at(self.start - timedelta(days=days), status="CANCELLED" if cancelled else "SCHEDULED")
            EventAssignment.objects.create(member=self.ana, event=past, function=role, status=status)
        preview = self.preview([(self.drums, 1), (self.keys, 1)])
        self.assertEqual(self.rows(preview), {(self.ana.pk, self.keys.pk)})
        self.assertEqual(preview.context["plan"]["missing"], 1)
