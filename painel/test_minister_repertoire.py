"""Event-specific permission regression tests, on the isolated test database."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song


class MinisterRepertoireTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.church = Church.objects.create(name="Igreja ministros")
        cls.team = Team.objects.create(church=cls.church, name="Vocal")
        cls.base = Team.objects.create(church=cls.church, name="Base")
        cls.foreign = Team.objects.create(church=Church.objects.create(name="Outra igreja"), name="Outra equipe")
        cls.minister = users.create_user(username="event_minister")
        cls.other = users.create_user(username="other_minister")
        cls.leader = users.create_user(username="event_leader")
        cls.admin = users.create_superuser(username="repertoire_admin", password="test-only")
        cls.member = TeamMember.objects.create(team=cls.team, user=cls.minister)
        cls.other_member = TeamMember.objects.create(team=cls.team, user=cls.other)
        TeamMember.objects.create(team=cls.base, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER)
        cls.role = MinistryFunction.objects.create(name="Ministro de louvor", category=MinistryFunction.Category.MINISTRY)
        cls.director = MinistryFunction.objects.create(name="Regente", category=MinistryFunction.Category.MINISTRY)
        cls.member.functions.add(cls.role, cls.director)
        cls.other_member.functions.add(cls.role)
        now = timezone.now()
        def event(name, offset, *, team=None, published=True, status=Event.Status.SCHEDULED):
            start = now + timedelta(days=offset)
            return Event.objects.create(team=team or cls.base, title=name, start_at=start,
                end_at=start+timedelta(hours=2), event_type=Event.EventType.SERVICE,
                is_published=published, status=status)
        cls.event = event("Culto do ministro", 5)
        cls.other_event = event("Outro culto", 6)
        cls.draft = event("Rascunho", 7, published=False)
        cls.past = event("Culto encerrado", -3)
        cls.cancelled = event("Cancelado", 8, status=Event.Status.CANCELLED)
        cls.foreign_event = event("Outra igreja", 9, team=cls.foreign)
        cls.director_event = event("Culto do regente", 10)
        for e in (cls.event, cls.other_event, cls.draft, cls.past, cls.cancelled, cls.director_event):
            e.additional_teams.add(cls.team)
        cls.assignment = EventAssignment.objects.create(event=cls.event, member=cls.member, function=cls.role)
        for e in (cls.draft, cls.past, cls.cancelled):
            EventAssignment.objects.create(event=e, member=cls.member, function=cls.role)
        EventAssignment.objects.create(event=cls.director_event, member=cls.member, function=cls.director)
        EventAssignment.objects.create(event=cls.other_event, member=cls.other_member, function=cls.role)
        cls.song = Song.objects.create(team=cls.base, title="Primeiro louvor", original_key="C")
        cls.second = Song.objects.create(team=cls.team, title="Segundo louvor", original_key="D")
        cls.foreign_song = Song.objects.create(team=cls.foreign, title="Música externa")
        cls.item = EventSong.objects.create(event=cls.event, song=cls.song, position=1)

    def setUp(self):
        self.client.force_login(self.minister)

    def url(self, name, *args):
        return reverse("painel:" + name, args=args)

    def add(self, event, song):
        return self.client.post(self.url("repertoire", event.pk), {"song": song.pk, "execution_key": "E", "notes": ""})

    def test_assigned_minister_adds_edits_reorders_and_removes(self):
        response = self.client.get(self.url("repertoire", self.event.pk))
        self.assertContains(response, "Adicionar música")
        self.assertTrue(response.context["minister_editor"])
        self.assertFalse(response.context["management_view"])
        self.assertFalse(response.context["can_edit_event"])
        self.assertEqual(response.context["new_song_team"], self.team)
        self.assertEqual(self.add(self.event, self.second).status_code, 302)
        item = EventSong.objects.get(event=self.event, song=self.second)
        response = self.client.post(self.url("repertoire_edit", self.event.pk, item.pk), {"execution_key": "F", "notes": "Nova observação"})
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.execution_key, "F")
        self.assertEqual(self.client.post(self.url("repertoire_move", self.event.pk, item.pk), {"direction": "up"}).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.position, 1)
        self.assertEqual(self.client.post(self.url("repertoire_remove", self.event.pk, item.pk)).status_code, 302)
        self.assertFalse(EventSong.objects.filter(pk=item.pk).exists())
        self.assertTrue(Song.objects.filter(pk=self.second.pk).exists())

    def test_minister_cannot_edit_other_draft_past_cancelled_or_nonminister_events(self):
        for e in (self.other_event, self.draft, self.past, self.cancelled, self.foreign_event, self.director_event):
            with self.subTest(event=e.title):
                self.assertEqual(self.add(e, self.second).status_code, 404)
        self.assertEqual(EventSong.objects.count(), 1)
        self.assertFalse(self.client.get(self.url("repertoire", self.other_event.pk)).context["can_manage"])

    def test_declined_removed_or_inactive_assignment_revokes_access(self):
        self.assignment.status = EventAssignment.Status.DECLINED
        self.assignment.save(update_fields=["status"])
        self.assertEqual(self.add(self.event, self.second).status_code, 404)
        self.assignment.status = EventAssignment.Status.PENDING
        self.assignment.save(update_fields=["status"])
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        self.assertEqual(self.add(self.event, self.second).status_code, 404)
        self.member.is_active = True
        self.member.save(update_fields=["is_active"])
        self.assignment.delete()
        self.assertEqual(self.add(self.event, self.second).status_code, 404)

    def test_no_cross_church_song_or_general_library_editing(self):
        response = self.add(self.event, self.foreign_song)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(EventSong.objects.filter(event=self.event, song=self.foreign_song).exists())
        self.assertEqual(self.client.get(self.url("song_create", self.team.pk)).status_code, 200)
        self.assertEqual(self.client.get(self.url("song_edit", self.song.pk)).status_code, 403)
        self.assertEqual(self.client.get(self.url("event_edit", self.event.pk)).status_code, 403)
        self.assertEqual(self.client.post(self.url("assignment_remove", self.assignment.pk)).status_code, 404)

    def test_library_add_form_only_lists_eligible_events(self):
        response = self.client.get(self.url("song_list"))
        self.assertContains(response, self.url("repertoire_add_from_library", self.second.pk))
        url = self.url("repertoire_add_from_library", self.second.pk)
        response = self.client.get(url)
        self.assertEqual(list(response.context["form"].fields["event"].queryset.values_list("pk", flat=True)), [self.event.pk])
        response = self.client.post(url, {"event": self.other_event.pk, "execution_key": "D"})
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(EventSong.objects.filter(song=self.second).exists())
        response = self.client.post(url, {"event": self.event.pk, "execution_key": "D"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(EventSong.objects.filter(event=self.event, song=self.second).exists())
        self.assertEqual(self.client.get(self.url("repertoire_add_from_library", self.foreign_song.pk)).status_code, 404)

    def test_existing_leader_and_admin_can_still_manage_drafts(self):
        for user in (self.leader, self.admin):
            self.client.force_login(user)
            response = self.client.get(self.url("repertoire", self.draft.pk))
            self.assertTrue(response.context["can_manage"])
            self.assertFalse(response.context["minister_editor"])

    def test_minister_can_create_library_song_but_not_edit_or_archive(self):
        self.assignment.delete()
        listing = self.client.get(self.url("song_list"))
        self.assertContains(listing, "Nova música")
        url = self.url("song_create", self.team.pk)
        response = self.client.get(url)
        self.assertNotIn("is_active", response.context["form"].fields)
        self.assertEqual(self.client.post(url, {"title":"Novo louvor","artist":"Cantor","is_active":""}).status_code, 302)
        song = Song.objects.get(title="Novo louvor")
        self.assertTrue(song.is_active)
        self.assertEqual(song.team_id, self.team.pk)
        self.assertEqual(self.client.get(self.url("song_edit", song.pk)).status_code, 403)
        self.assertEqual(self.client.post(self.url("song_edit", song.pk), {"title":"Alterada"}).status_code, 403)
        response = self.client.post(url, {"title":"NOVO LOUVOR","artist":"CANTOR"})
        self.assertContains(response, "já está cadastrada")
        self.assertEqual(Song.objects.filter(title__iexact="novo louvor").count(), 1)
        for team in (self.base, self.foreign):
            self.assertEqual(self.client.post(self.url("song_create", team.pk), {"title":"Inválida"}).status_code, 404)

    def test_minister_can_create_from_assigned_event_and_then_add(self):
        url = self.url("song_create", self.team.pk)
        page = self.client.get(self.url("repertoire", self.event.pk))
        self.assertContains(page, f'{url}?evento={self.event.pk}')
        response = self.client.post(url + f"?evento={self.event.pk}", {"title":"Novo para o culto"})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(self.url("repertoire", self.event.pk)))
        song = Song.objects.get(title="Novo para o culto")
        self.assertFalse(EventSong.objects.filter(event=self.event, song=song).exists())
        self.assertEqual(self.add(self.event, song).status_code, 302)
        self.assertEqual(self.client.post(url + f"?evento={self.other_event.pk}", {"title":"Inválida"}).status_code, 404)

    def test_inactive_minister_function_cannot_create_even_with_other_active_role(self):
        self.role.is_active = False
        self.role.save(update_fields=["is_active"])
        self.assertNotContains(self.client.get(self.url("song_list")), "Nova música")
        self.assertEqual(self.client.post(self.url("song_create", self.team.pk), {"title":"Inválida"}).status_code, 403)
        self.role.is_active = True
        self.role.save(update_fields=["is_active"])
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        self.assertEqual(self.client.post(self.url("song_create", self.team.pk), {"title":"Inválida"}).status_code, 403)
