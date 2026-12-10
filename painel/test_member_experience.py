"""Member experience: run only with config.test_settings."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song


class MemberExperienceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user(username="member_experience")
        cls.leader = users.create_user(username="leader_experience")
        cls.unlinked = users.create_user(username="unlinked_experience")
        cls.inactive = users.create_user(username="inactive_experience")
        cls.other = users.create_user(username="private_roster_member")
        cls.admin = users.create_superuser(username="admin_experience", password="Test-only-873!")
        church = Church.objects.create(name="Igreja de teste")
        other_church = Church.objects.create(name="Igreja privada")
        cls.team = Team.objects.create(church=church, name="Base X")
        cls.vocal = Team.objects.create(church=church, name="Louvor")
        cls.other_team = Team.objects.create(church=other_church, name="Outra equipe")
        cls.link = TeamMember.objects.create(user=cls.member, team=cls.team)
        TeamMember.objects.create(user=cls.leader, team=cls.team, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.inactive, team=cls.team, is_active=False)
        cls.vocal_link = TeamMember.objects.create(user=cls.other, team=cls.vocal)
        fn = MinistryFunction.objects.create(name="Tenor teste", category=MinistryFunction.Category.VOCAL)
        cls.vocal_link.functions.add(fn)
        # Use an afternoon local time, safely within the selected day.
        cls.day = timezone.localdate() + timedelta(days=5)
        start = timezone.now() + timedelta(days=5)
        start = timezone.localtime(start).replace(hour=14, minute=0, second=0, microsecond=0)
        cls.query = {"mes": cls.day.strftime("%Y-%m"), "dia": cls.day.isoformat()}
        def event(team, title, published=True, status=Event.Status.SCHEDULED):
            return Event.objects.create(team=team, title=title, event_type=Event.EventType.SERVICE,
                start_at=start, end_at=start + timedelta(hours=2), is_published=published, status=status)
        cls.event = event(cls.vocal, "Culto sem escala pessoal")
        cls.own_event = event(cls.team, "Culto Base X")
        cls.draft = event(cls.vocal, "Rascunho privado", False)
        cls.cancelled = event(cls.vocal, "Culto cancelado", status=Event.Status.CANCELLED)
        cls.foreign = event(cls.other_team, "Culto outra igreja")
        cls.event.notes = "Observacao interna reservada"
        cls.event.save(update_fields=["notes"])
        EventAssignment.objects.create(event=cls.event, member=cls.vocal_link, function=fn)
        cls.song = Song.objects.create(team=cls.vocal, title="Musica vocal compartilhada")
        cls.archived = Song.objects.create(team=cls.vocal, title="Musica arquivada", is_active=False)
        cls.private_song = Song.objects.create(team=cls.other_team, title="Musica privada")
        cls.item = EventSong.objects.create(event=cls.event, song=cls.song, position=1)

    def url(self, name, *args):
        return reverse("painel:" + name, args=args)

    def test_member_menu_hides_management_and_leader_menu_keeps_it(self):
        for user, visible in ((self.member, False), (self.unlinked, False), (self.inactive, False), (self.leader, True), (self.admin, True)):
            self.client.force_login(user)
            response = self.client.get(self.url("dashboard"))
            if visible:
                self.assertContains(response, 'class="side-heading">' + ('ADMINISTRAÇÃO' if user.is_superuser else 'GESTÃO MINISTERIAL'))
                self.assertContains(response, f'href="{self.url("member_list")}"')
            else:
                self.assertNotContains(response, 'class="side-heading">GESTÃO MINISTERIAL')
                self.assertNotContains(response, 'class="side-heading">ADMINISTRAÇÃO')
                self.assertNotContains(response, f'href="{self.url("member_list")}"')
                self.assertNotContains(response, f'href="{self.url("team_list")}"')

    def test_calendar_general_but_agenda_personal(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("calendar_view"), self.query)
        self.assertEqual({e.pk for e in response.context["selected_events"]}, {self.event.pk, self.own_event.pk})
        self.assertFalse(self.client.get(self.url("agenda_list")).context["events"].exists())
        response = self.client.get(self.url("calendar_view"), dict(self.query, modo="gerenciar"))
        self.assertFalse(response.context["management"])
        self.assertEqual({e.pk for e in response.context["selected_events"]}, {self.event.pk, self.own_event.pk})

    def test_calendar_management_still_team_scoped(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.url("calendar_view"), dict(self.query, modo="gerenciar"))
        self.assertTrue(response.context["management"])
        self.assertEqual([e.pk for e in response.context["selected_events"]], [self.own_event.pk])

    def test_other_team_published_event_details_and_repertoire_are_read_only(self):
        self.client.force_login(self.member)
        url = self.url("event_detail", self.event.pk)
        response = self.client.get(url)
        self.assertContains(response, self.event.title)
        self.assertFalse(response.context["can_view_scale"])
        self.assertEqual(response.context["groups"], [])
        self.assertNotContains(response, self.other.username)
        self.assertNotContains(response, self.event.notes)
        self.assertEqual(self.client.post(url).status_code, 404)
        response = self.client.get(self.url("repertoire", self.event.pk))
        self.assertContains(response, self.song.title)
        self.assertFalse(response.context["can_manage"])
        self.assertEqual(self.client.post(self.url("repertoire_remove", self.event.pk, self.item.pk)).status_code, 404)
        self.assertTrue(EventSong.objects.filter(pk=self.item.pk).exists())
        for event in (self.draft, self.foreign, self.cancelled):
            self.assertEqual(self.client.get(self.url("event_detail", event.pk)).status_code, 404)
            self.assertEqual(self.client.get(self.url("repertoire", event.pk)).status_code, 404)

    def test_member_can_read_active_library_and_not_edit(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url("song_list"))
        self.assertContains(response, self.song.title)
        self.assertNotContains(response, self.archived.title)
        self.assertNotContains(response, self.private_song.title)
        self.assertNotContains(response, "+ Adicionar ao repertório")
        self.assertEqual(self.client.get(self.url("song_edit", self.song.pk)).status_code, 403)

    def test_member_can_register_availability(self):
        self.client.force_login(self.member)
        url = self.url("availability_list")
        response = self.client.get(url)
        self.assertTrue(response.context["has_membership"])
        self.assertContains(response, "Registrar indisponibilidade")
        response = self.client.post(url, {"member": self.link.pk, "start_date": self.day.isoformat(), "end_date": self.day.isoformat()})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Unavailability.objects.filter(member=self.link, start_date=self.day).exists())

    def test_accounts_without_active_membership_do_not_receive_church_data(self):
        for user in (self.unlinked, self.inactive):
            self.client.force_login(user)
            response = self.client.get(self.url("availability_list"))
            self.assertFalse(response.context["has_membership"])
            self.assertContains(response, "Sua conta ainda não está vinculada")
            self.assertFalse(self.client.get(self.url("calendar_view"), self.query).context["selected_events"])
            self.assertNotContains(self.client.get(self.url("song_list")), self.song.title)
            self.assertEqual(self.client.get(self.url("event_detail", self.event.pk)).status_code, 404)
            self.assertContains(self.client.get(self.url("dashboard")), "Você ainda não está vinculado")
