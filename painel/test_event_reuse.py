"""Regression coverage for reuse; use the isolated config.test_settings."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song
from notificacoes.models import EventUpdateNotice


class EventReuseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        church = Church.objects.create(name="Igreja teste cópia")
        other = Church.objects.create(name="Igreja externa")
        cls.base = Team.objects.create(name="Base X", church=church)
        cls.vocal = Team.objects.create(name="Vocal", church=church)
        cls.other = Team.objects.create(name="Base Y", church=church)
        cls.foreign_team = Team.objects.create(name="Equipe externa", church=other)
        cls.leader = users.create_user(username="reuse_leader")
        cls.other_leader = users.create_user(username="reuse_other_leader")
        cls.foreign_leader = users.create_user(username="reuse_foreign_leader")
        cls.vocal_leader = users.create_user(username="reuse_vocal_leader")
        cls.admin = users.create_superuser(username="reuse_admin", password="test-only-password")
        for user, team in ((cls.leader, cls.base), (cls.other_leader, cls.other),
                           (cls.foreign_leader, cls.foreign_team), (cls.vocal_leader, cls.vocal)):
            TeamMember.objects.create(user=user, team=team, access_level=TeamMember.AccessLevel.LEADER)
        cls.instrument = MinistryFunction.objects.create(name="Bateria teste", category=MinistryFunction.Category.INSTRUMENT)
        cls.other_instrument = MinistryFunction.objects.create(name="Baixo teste", category=MinistryFunction.Category.INSTRUMENT)
        cls.voice = MinistryFunction.objects.create(name="Tenor teste", category=MinistryFunction.Category.VOCAL)
        cls.member = users.create_user(username="reuse_member", first_name="Ana Disponível")
        cls.link = TeamMember.objects.create(user=cls.member, team=cls.base)
        cls.link.functions.add(cls.instrument, cls.other_instrument, cls.voice)
        def member(name, team=cls.base, active=True):
            link = TeamMember.objects.create(user=users.create_user(username="reuse_"+name.lower().split()[0], first_name=name), team=team, is_active=active)
            link.functions.add(cls.instrument, cls.voice)
            return link
        cls.unavailable = member("Bruno Indisponível")
        cls.declined = member("Carlos Recusado")
        cls.inactive = member("Dora Inativa", active=False)
        cls.vocal_link = member("Eva Vocal", team=cls.vocal)
        cls.revoked = member("Felipe Revogado")
        cls.foreign_link = member("Pessoa Externa", team=cls.foreign_team)
        cls.now = timezone.now()
        def event(team, title, days, published=False, status=Event.Status.SCHEDULED):
            start = cls.now + timedelta(days=days)
            return Event.objects.create(team=team, title=title, event_type=Event.EventType.SERVICE,
                start_at=start, end_at=start+timedelta(hours=2), status=status, is_published=published)
        cls.source = event(cls.base, "Culto anterior", -7, True)
        cls.source.additional_teams.add(cls.vocal)
        cls.target = event(cls.base, "Novo culto", 7)
        cls.target.additional_teams.add(cls.vocal)
        cls.published_target = event(cls.base, "Publicado", 8, True)
        cls.cancelled = event(cls.base, "Cancelado", -2, True, Event.Status.CANCELLED)
        cls.foreign = event(cls.foreign_team, "Outra igreja", -2, True)
        cls.other_draft = event(cls.other, "Rascunho restrito", -2)
        cls.other_public = event(cls.other, "Repertório público", -2, True)
        cls.later = event(cls.base, "Posterior ao destino", 10, True)
        cls.earlier_draft = event(cls.base, "Rascunho anterior autorizado", -1)
        cls.old_assignment = EventAssignment.objects.create(event=cls.source, member=cls.link, function=cls.instrument,
            status=EventAssignment.Status.CONFIRMED, notes="Anotação antiga secreta")
        for link, fn, status in ((cls.link, cls.voice, EventAssignment.Status.PENDING),
            (cls.unavailable, cls.instrument, EventAssignment.Status.CONFIRMED),
            (cls.declined, cls.instrument, EventAssignment.Status.DECLINED),
            (cls.inactive, cls.instrument, EventAssignment.Status.PENDING),
            (cls.vocal_link, cls.voice, EventAssignment.Status.CONFIRMED),
            (cls.revoked, cls.instrument, EventAssignment.Status.PENDING),
            (cls.foreign_link, cls.instrument, EventAssignment.Status.PENDING)):
            EventAssignment.objects.create(event=cls.source, member=link, function=fn, status=status)
        cls.revoked.functions.remove(cls.instrument)
        target_day = timezone.localtime(cls.target.start_at).date()
        Unavailability.objects.create(member=cls.unavailable, start_date=target_day, end_date=target_day)
        cls.song1 = Song.objects.create(team=cls.base, title="Primeira música", original_key="C")
        cls.song2 = Song.objects.create(team=cls.vocal, title="Segunda música", original_key="D")
        cls.archived = Song.objects.create(team=cls.base, title="Arquivada", is_active=False)
        cls.foreign_song = Song.objects.create(team=cls.foreign_team, title="Faixa externa")
        cls.existing_song = Song.objects.create(team=cls.base, title="Já no destino")
        for position, song, key in ((1, cls.song1, "G"), (2, cls.song2, "F"),
                                    (3, cls.archived, "E"), (4, cls.foreign_song, "D"),
                                    (5, cls.existing_song, "C")):
            EventSong.objects.create(event=cls.source, song=song, position=position, execution_key=key,
                                     notes="Observação antiga")
        EventSong.objects.create(event=cls.target, song=cls.existing_song, position=1, execution_key="A", notes="Preservar")
        EventSong.objects.create(event=cls.other_public, song=cls.song2, position=1, execution_key="Bb")

    def url(self, mode="escala", target=None):
        return reverse("painel:event_reuse", args=[(target or self.target).pk, mode])

    def preview(self, mode="escala", source=None):
        return self.client.get(self.url(mode), {"source": (source or self.source).pk})

    def apply(self, mode="escala", source=None):
        return self.client.post(self.url(mode), {"source": (source or self.source).pk})

    def test_controls_only_in_future_drafts_for_managers(self):
        self.client.force_login(self.leader)
        self.assertContains(self.client.get(reverse("painel:event_detail", args=[self.target.pk])), self.url())
        self.assertContains(self.client.get(reverse("painel:repertoire", args=[self.target.pk])), self.url("repertorio"))
        self.assertNotContains(self.client.get(reverse("painel:event_detail", args=[self.published_target.pk])), self.url(target=self.published_target))
        self.assertNotContains(self.client.get(reverse("painel:repertoire", args=[self.published_target.pk])), self.url("repertorio", self.published_target))
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_target_permissions_and_status_enforced_on_post(self):
        for user in (self.member, self.other_leader, self.foreign_leader):
            self.client.force_login(user)
            for mode in ("escala", "repertorio"):
                self.assertEqual(self.apply(mode).status_code, 404)
        self.client.force_login(self.leader)
        for target in (self.source, self.published_target, self.cancelled, self.foreign, self.earlier_draft):
            self.assertEqual(self.client.post(self.url(target=target), {"source": self.source.pk}).status_code, 404)
        self.assertEqual(self.client.get(self.url("invalid")).status_code, 404)
        self.assertFalse(self.target.assignments.exists())

    def test_source_choice_does_not_allow_foreign_unpublished_or_cancelled(self):
        self.client.force_login(self.leader)
        for mode in ("escala", "repertorio"):
            choices = set(self.client.get(self.url(mode)).context["form"].fields["source"].queryset.values_list("pk", flat=True))
            self.assertIn(self.source.pk, choices)
            self.assertIn(self.earlier_draft.pk, choices)
            for event in (self.foreign, self.cancelled, self.other_draft, self.target, self.later):
                self.assertNotIn(event.pk, choices)
                r = self.apply(mode, event)
                self.assertTrue(r.context["form"].errors)
                self.assertFalse(r.context["applied"])
        self.assertFalse(self.target.assignments.exists())
        self.assertEqual(self.target.repertoire_items.count(), 1)

    def test_preview_is_read_only_and_scoped(self):
        self.client.force_login(self.leader)
        r = self.preview()
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(r.context["eligible_count"], 2)
        self.assertEqual(r.context["skipped_count"], 4)
        self.assertContains(r, "indisponível")
        self.assertNotContains(r, "Eva Vocal")
        self.assertNotContains(r, "Pessoa Externa")
        self.assertNotContains(r, "Anotação antiga secreta")
        self.assertFalse(self.target.assignments.exists())

    def test_copy_resets_confirmation_and_leaves_source_intact(self):
        self.client.force_login(self.leader)
        r = self.apply()
        self.assertEqual(r.context["eligible_count"], 2)
        self.assertEqual(set(self.target.assignments.values_list("function_id", flat=True)), {self.instrument.pk, self.voice.pk})
        self.assertEqual(set(self.target.assignments.values_list("status", flat=True)), {EventAssignment.Status.PENDING})
        self.assertFalse(self.target.assignments.exclude(notes="").exists())
        self.old_assignment.refresh_from_db()
        self.assertEqual(self.old_assignment.status, EventAssignment.Status.CONFIRMED)
        self.assertEqual(self.old_assignment.notes, "Anotação antiga secreta")
        self.target.refresh_from_db()
        self.assertFalse(self.target.is_published)
        self.assertFalse(EventUpdateNotice.objects.filter(event=self.target).exists())
        self.assertEqual(self.apply().context["eligible_count"], 0)
        self.assertEqual(self.target.assignments.count(), 2)

    def test_other_leader_copies_only_own_team_and_admin_can_copy_both(self):
        self.client.force_login(self.vocal_leader)
        r = self.apply()
        self.assertEqual(r.context["eligible_count"], 1)
        self.assertEqual(self.target.assignments.get().member_id, self.vocal_link.pk)
        self.client.force_login(self.admin)
        self.assertEqual(self.apply().context["eligible_count"], 2)
        self.assertEqual(self.target.assignments.count(), 3)

    def test_existing_assignments_and_exclusive_roles_are_preserved(self):
        self.client.force_login(self.leader)
        existing = EventAssignment.objects.create(event=self.target, member=self.link,
            function=self.other_instrument, status=EventAssignment.Status.CONFIRMED, notes="Manter")
        r = self.apply()
        self.assertEqual(r.context["eligible_count"], 1)
        self.assertFalse(self.target.assignments.filter(function=self.instrument).exists())
        existing.refresh_from_db()
        self.assertEqual(existing.notes, "Manter")
        self.assertEqual(existing.status, EventAssignment.Status.CONFIRMED)

    def test_conflict_with_other_event_is_revalidated_after_preview(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.preview().context["eligible_count"], 2)
        conflicting = Event.objects.create(team=self.base, title="Conflito novo", event_type=Event.EventType.SERVICE,
            start_at=self.target.start_at, end_at=self.target.end_at)
        EventAssignment.objects.create(event=conflicting, member=self.link, function=self.instrument)
        r = self.apply()
        self.assertEqual(r.context["eligible_count"], 0)
        self.assertContains(r, "outro evento neste horário")
        self.assertFalse(self.target.assignments.exists())

    def test_copy_repertoire_keeps_keys_order_and_existing_items(self):
        self.client.force_login(self.leader)
        preview = self.preview("repertorio")
        self.assertEqual(preview.context["eligible_count"], 2)
        self.assertEqual(preview.context["skipped_count"], 2)
        self.assertNotContains(preview, "Faixa externa")
        self.assertNotContains(preview, "Observação antiga")
        self.assertEqual(self.target.repertoire_items.count(), 1)
        result = self.apply("repertorio")
        self.assertEqual(result.context["eligible_count"], 2)
        self.assertEqual(list(self.target.repertoire_items.order_by("position").values_list("song_id", "position", "execution_key", "notes")), [
            (self.existing_song.pk, 1, "A", "Preservar"), (self.song1.pk, 2, "G", ""), (self.song2.pk, 3, "F", "")])
        self.assertEqual(self.source.repertoire_items.count(), 5)
        self.assertEqual(self.apply("repertorio").context["eligible_count"], 0)
        self.assertFalse(EventUpdateNotice.objects.filter(event=self.target).exists())

    def test_same_church_published_repertoire_available_without_managing_source_team(self):
        self.client.force_login(self.leader)
        self.assertNotIn(self.other_public.pk, self.client.get(self.url()).context["form"].fields["source"].queryset.values_list("pk", flat=True))
        self.assertEqual(self.apply("repertorio", self.other_public).context["eligible_count"], 1)
        self.assertEqual(self.target.repertoire_items.get(song=self.song2).execution_key, "Bb")

    def test_song_archived_after_preview_is_skipped(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.preview("repertorio").context["eligible_count"], 2)
        Song.objects.filter(pk=self.song1.pk).update(is_active=False)
        self.assertEqual(self.apply("repertorio").context["eligible_count"], 1)
        self.assertFalse(self.target.repertoire_items.filter(song=self.song1).exists())

    def test_publish_after_preview_prevents_copy(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.preview().context["eligible_count"], 2)
        Event.objects.filter(pk=self.target.pk).update(is_published=True)
        self.assertEqual(self.apply().status_code, 404)
        self.assertFalse(self.target.assignments.exists())

    def test_copying_roster_skips_guests_without_blocking_repertoire(self):
        self.target.guest_teams.add(self.base)
        self.client.force_login(self.leader)
        self.assertEqual(self.apply().status_code, 404)
        self.assertEqual(self.apply("repertorio").status_code, 200)
        self.assertTrue(self.target.repertoire_items.filter(song=self.song1).exists())
        self.client.force_login(self.admin)
        self.assertEqual(self.apply().status_code, 200)
        self.assertEqual(self.target.assignments.get().member, self.vocal_link)
