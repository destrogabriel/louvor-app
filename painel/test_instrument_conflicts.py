"""Run with --settings=config.test_settings (isolated SQLite database)."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.forms.models import inlineformset_factory
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.admin import EventAssignmentFormSet
from escalas.models import Event, EventAssignment
from igrejas.models import Church


class InstrumentConflictTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        church = Church.objects.create(name="Igreja teste")
        cls.base = Team.objects.create(name="Base X", church=church)
        cls.extra = Team.objects.create(name="Base Y", church=church)
        cls.vocal = Team.objects.create(name="Louvor", church=church)
        users = get_user_model().objects
        cls.leader = users.create_superuser(username="leader", password="test-only")
        cls.musician = users.create_user(username="musician")
        cls.second_musician = users.create_user(username="other_musician")
        cls.drums = MinistryFunction.objects.create(name="Bateria", category=MinistryFunction.Category.INSTRUMENT)
        cls.keys = MinistryFunction.objects.create(name="Teclado", category=MinistryFunction.Category.INSTRUMENT)
        cls.voice = MinistryFunction.objects.create(name="Tenor", category=MinistryFunction.Category.VOCAL)
        cls.minister = MinistryFunction.objects.create(name="Ministro", category=MinistryFunction.Category.MINISTRY)
        cls.soprano = MinistryFunction.objects.create(name="Soprano", category=MinistryFunction.Category.VOCAL)
        cls.member = TeamMember.objects.create(team=cls.base, user=cls.musician)
        cls.member.functions.add(cls.drums, cls.keys, cls.voice)
        cls.extra_member = TeamMember.objects.create(team=cls.extra, user=cls.musician)
        cls.extra_member.functions.add(cls.keys, cls.drums)
        cls.singer = TeamMember.objects.create(team=cls.vocal, user=cls.musician)
        cls.singer.functions.add(cls.voice, cls.minister, cls.soprano)
        cls.other_member = TeamMember.objects.create(team=cls.base, user=cls.second_musician)
        cls.other_member.functions.add(cls.keys)
        start = timezone.localtime(timezone.now() + timedelta(days=5)).replace(hour=9, minute=0, second=0, microsecond=0)
        cls.event = Event.objects.create(team=cls.base, title="Culto", event_type=Event.EventType.SERVICE,
                                         start_at=start, end_at=start + timedelta(hours=2))
        cls.event.additional_teams.add(cls.extra, cls.vocal)

    def add(self, member, function, event=None, status=EventAssignment.Status.PENDING):
        assignment = EventAssignment(event=event or self.event, member=member, function=function, status=status)
        assignment.full_clean()
        assignment.save()
        return assignment

    def test_instrument_and_vocal_allowed_in_either_order(self):
        voice = self.add(self.singer, self.voice)
        instrument = self.add(self.member, self.drums)
        voice.delete()
        self.add(self.singer, self.voice)
        instrument.full_clean()
        self.assertEqual(self.event.assignments.count(), 2)

    def test_two_instruments_same_membership_rejected(self):
        self.add(self.member, self.drums)
        with self.assertRaisesMessage(ValidationError, "já está escalado em um instrumento"):
            self.add(self.member, self.keys)

    def test_two_instruments_across_memberships_rejected(self):
        self.add(self.member, self.drums)
        with self.assertRaisesMessage(ValidationError, "já está escalado em um instrumento"):
            self.add(self.extra_member, self.keys)
        with self.assertRaises(ValidationError):
            self.add(self.extra_member, self.drums)

    def test_other_musician_can_play(self):
        self.add(self.member, self.drums)
        self.add(self.other_member, self.keys)
        self.assertEqual(self.event.assignments.count(), 2)

    def test_declined_instrument_does_not_block_replacement(self):
        declined = self.add(self.member, self.drums, status=EventAssignment.Status.DECLINED)
        self.add(self.member, self.keys)
        declined.status = EventAssignment.Status.CONFIRMED
        with self.assertRaises(ValidationError):
            declined.full_clean()

    def test_confirmed_instrument_blocks_and_self_validation_is_allowed(self):
        assignment = self.add(self.member, self.drums, status=EventAssignment.Status.CONFIRMED)
        assignment.full_clean()
        with self.assertRaises(ValidationError):
            self.add(self.member, self.keys)

    def test_separate_nonoverlapping_services_same_day(self):
        self.add(self.member, self.drums)
        later = Event.objects.create(team=self.base, title="Culto da noite", event_type="SERVICE",
            start_at=self.event.start_at + timedelta(hours=10), end_at=self.event.end_at + timedelta(hours=10))
        self.add(self.member, self.keys, event=later)
        self.assertEqual(self.event.assignments.count(), 1)
        self.assertEqual(later.assignments.count(), 1)

    def test_overlapping_other_event_remains_blocked(self):
        self.add(self.member, self.drums)
        other = Event.objects.create(team=self.extra, title="Outro culto", event_type="SERVICE",
            start_at=self.event.start_at + timedelta(minutes=30), end_at=self.event.end_at)
        with self.assertRaisesMessage(ValidationError, "outro evento neste horário"):
            self.add(self.extra_member, self.keys, event=other)

    def test_choices_and_forged_post_and_removal(self):
        instrument = self.add(self.member, self.drums)
        self.client.force_login(self.leader)
        url = reverse("painel:event_detail", args=[self.event.pk])
        response = self.client.get(url)
        choices = response.context["form"].member_functions
        self.assertEqual(choices[str(self.member.pk)], [[str(self.voice.pk), self.voice.name]])
        self.assertEqual(choices[str(self.extra_member.pk)], [])
        self.assertIn([str(self.keys.pk), self.keys.name], choices[str(self.other_member.pk)])
        response = self.client.post(url, {"member": self.extra_member.pk, "function": self.keys.pk, "notes": ""})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "já está escalado em um instrumento")
        self.assertEqual(self.event.assignments.count(), 1)
        self.assertEqual(self.client.post(url, {"member": self.singer.pk, "function": self.voice.pk, "notes": ""}).status_code, 302)
        self.assertEqual(self.client.post(reverse("painel:assignment_remove", args=[instrument.pk])).status_code, 302)
        choices = self.client.get(url).context["form"].member_functions
        self.assertIn([str(self.keys.pk), self.keys.name], choices[str(self.extra_member.pk)])
        self.assertEqual(self.client.post(url, {"member": self.extra_member.pk, "function": self.keys.pk, "notes": ""}).status_code, 302)

    def test_old_invalid_draft_cannot_be_published(self):
        self.add(self.member, self.drums)
        # Simulate an old row created before the validation existed.
        extra = EventAssignment.objects.create(event=self.event, member=self.extra_member, function=self.keys)
        self.client.force_login(self.leader)
        url = reverse("painel:event_publish", args=[self.event.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_published)
        extra.delete()
        self.assertEqual(self.client.post(url).status_code, 302)
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_published)

    def test_admin_inline_rejects_two_new_instruments(self):
        formset_cls = inlineformset_factory(Event, EventAssignment,
            formset=EventAssignmentFormSet, fields=("member", "function", "status", "notes"), extra=2)
        prefix = formset_cls.get_default_prefix()
        data = {f"{prefix}-TOTAL_FORMS": "2", f"{prefix}-INITIAL_FORMS": "0",
                f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000"}
        for i, member, function in [(0, self.member, self.drums), (1, self.extra_member, self.keys)]:
            data.update({f"{prefix}-{i}-member": str(member.pk), f"{prefix}-{i}-function": str(function.pk),
                         f"{prefix}-{i}-status": EventAssignment.Status.PENDING, f"{prefix}-{i}-notes": ""})
        formset = formset_cls(data, instance=self.event)
        self.assertFalse(formset.is_valid())
        self.assertIn("dois instrumentos", str(formset.non_form_errors()))

    def test_two_vocal_roles_and_ministry_are_mutually_exclusive(self):
        voice = self.add(self.singer, self.voice)
        for member, function in ((self.singer, self.soprano), (self.singer, self.minister),
                                 (self.member, self.voice)):
            with self.assertRaisesMessage(ValidationError, "função vocal ou de ministração"):
                self.add(member, function)
        voice.delete()
        self.add(self.singer, self.minister)
        with self.assertRaisesMessage(ValidationError, "função vocal ou de ministração"):
            self.add(self.singer, self.voice)
        self.add(self.member, self.drums)
        self.assertEqual(self.event.assignments.count(), 2)

    def test_vocal_choices_and_forged_post(self):
        minister = self.add(self.singer, self.minister)
        self.client.force_login(self.leader)
        url = reverse("painel:event_detail", args=[self.event.pk])
        choices = self.client.get(url).context["form"].member_functions
        self.assertEqual(choices[str(self.singer.pk)], [])
        self.assertNotIn([str(self.voice.pk), self.voice.name], choices[str(self.member.pk)])
        self.assertIn([str(self.drums.pk), self.drums.name], choices[str(self.member.pk)])
        response = self.client.post(url, {"member": self.singer.pk, "function": self.soprano.pk})
        self.assertContains(response, "função vocal ou de ministração")
        self.assertEqual(self.event.assignments.count(), 1)
        minister.delete()
        choices = self.client.get(url).context["form"].member_functions
        self.assertIn([str(self.soprano.pk), self.soprano.name], choices[str(self.singer.pk)])

    def test_declined_vocal_does_not_block_minister_but_reconfirmation_does(self):
        voice = self.add(self.singer, self.voice, status=EventAssignment.Status.DECLINED)
        self.add(self.singer, self.minister)
        voice.status = EventAssignment.Status.CONFIRMED
        with self.assertRaisesMessage(ValidationError, "função vocal ou de ministração"):
            voice.full_clean()

    def test_old_invalid_vocal_draft_cannot_be_published(self):
        self.add(self.singer, self.voice)
        conflict = EventAssignment.objects.create(event=self.event, member=self.singer, function=self.minister)
        self.client.force_login(self.leader)
        url = reverse("painel:event_publish", args=[self.event.pk])
        self.assertEqual(self.client.post(url).status_code, 302)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_published)
        conflict.delete()
        self.assertEqual(self.client.post(url).status_code, 302)
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_published)

    def test_admin_inline_rejects_voice_and_ministry_together(self):
        formset_cls = inlineformset_factory(Event, EventAssignment,
            formset=EventAssignmentFormSet, fields=("member", "function", "status", "notes"), extra=2)
        prefix = formset_cls.get_default_prefix()
        data = {f"{prefix}-TOTAL_FORMS": "2", f"{prefix}-INITIAL_FORMS": "0",
                f"{prefix}-MIN_NUM_FORMS": "0", f"{prefix}-MAX_NUM_FORMS": "1000"}
        for i, member, function in [(0, self.member, self.voice), (1, self.singer, self.minister)]:
            data.update({f"{prefix}-{i}-member": str(member.pk), f"{prefix}-{i}-function": str(function.pk),
                         f"{prefix}-{i}-status": EventAssignment.Status.PENDING, f"{prefix}-{i}-notes": ""})
        formset = formset_cls(data, instance=self.event)
        self.assertFalse(formset.is_valid())
        self.assertIn("duas funções vocais ou de ministração", str(formset.non_form_errors()))

    def picker(self, team):
        self.client.force_login(self.leader)
        url = reverse("painel:event_detail", args=[self.event.pk])
        response = self.client.get(url, {"equipe": team.pk})
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        visible = {str(value) for value, label in form.fields["member"].choices if value != ""}
        return form, visible

    def test_member_picker_hides_occupied_group_and_restores_after_removal(self):
        assignment = self.add(self.member, self.drums)
        # Same user in a second team with instruments only.
        form, visible = self.picker(self.extra)
        self.assertNotIn(str(self.extra_member.pk), visible)
        self.assertNotIn(f'value="{self.extra_member.pk}"', str(form["member"]))
        self.assertIn("Nenhum integrante com função disponível", str(form["member"]))
        self.assertEqual(self.client.post(reverse("painel:assignment_remove", args=[assignment.pk])).status_code, 302)
        form, visible = self.picker(self.extra)
        self.assertIn(str(self.extra_member.pk), visible)
        self.assertIn(f'value="{self.extra_member.pk}"', str(form["member"]))

    def test_member_picker_keeps_compatible_vocal_role_until_used(self):
        self.add(self.member, self.drums)
        form, visible = self.picker(self.base)
        self.assertIn(str(self.member.pk), visible)
        self.assertIn(str(self.other_member.pk), visible)
        self.assertEqual(form.member_functions[str(self.member.pk)], [[str(self.voice.pk), self.voice.name]])
        url = reverse("painel:event_detail", args=[self.event.pk]) + f"?equipe={self.base.pk}"
        response = self.client.post(url, {"member": self.member.pk, "function": self.voice.pk, "notes": ""}, follow=True)
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertNotIn(f'value="{self.member.pk}"', str(form["member"]))
        self.assertIn(f'value="{self.other_member.pk}"', str(form["member"]))
        self.assertEqual(self.event.assignments.count(), 2)

    def test_member_picker_hides_links_without_active_functions(self):
        self.other_member.functions.clear()
        inactive = MinistryFunction.objects.create(name="Desativada", category=MinistryFunction.Category.OTHER, is_active=False)
        self.other_member.functions.add(inactive)
        form, visible = self.picker(self.base)
        self.assertNotIn(str(self.other_member.pk), visible)
        self.assertIn(str(self.member.pk), visible)
        self.assertEqual(form.member_functions[str(self.other_member.pk)], [])

    def test_member_picker_filters_exact_duplicate_technical_role(self):
        sound = MinistryFunction.objects.create(name="Som", category=MinistryFunction.Category.TECHNICAL)
        lights = MinistryFunction.objects.create(name="Luz", category=MinistryFunction.Category.TECHNICAL)
        self.other_member.functions.set([sound, lights])
        self.add(self.other_member, sound)
        form, visible = self.picker(self.base)
        self.assertIn(str(self.other_member.pk), visible)
        self.assertEqual(form.member_functions[str(self.other_member.pk)], [[str(lights.pk), lights.name]])
        self.add(self.other_member, lights)
        _, visible = self.picker(self.base)
        self.assertNotIn(str(self.other_member.pk), visible)

    def test_member_picker_preserves_other_role_after_decline(self):
        self.member.functions.set([self.drums, self.keys])
        self.add(self.member, self.drums, status=EventAssignment.Status.DECLINED)
        form, visible = self.picker(self.base)
        self.assertIn(str(self.member.pk), visible)
        self.assertEqual(form.member_functions[str(self.member.pk)], [[str(self.keys.pk), self.keys.name]])
