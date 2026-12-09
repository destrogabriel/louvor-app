"""Run with the isolated config.test_settings, never against production data."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from equipe.models import MinistryFunction, Team, TeamMember, Unavailability
from escalas.models import Event, EventAssignment
from igrejas.models import Church
from musicas.models import EventSong, Song
from notificacoes.models import AssignmentNoticeRead, EventUpdateNotice


class AccessPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_superuser(username='admin_permissions', password='Test-only-873!')
        cls.leader = User.objects.create_user(username='leader_permissions')
        cls.second_leader = User.objects.create_user(username='second_leader_permissions')
        cls.member = User.objects.create_user(username='member_permissions')
        cls.other = User.objects.create_user(username='other_permissions')
        cls.inactive = User.objects.create_user(username='inactive_membership')
        cls.staff = User.objects.create_user(username='staff_permissions', is_staff=True, password='Test-only-873!')
        cls.church = Church.objects.create(name='Igreja A')
        cls.other_church = Church.objects.create(name='Igreja B')
        cls.base = Team.objects.create(name='Base X', church=cls.church)
        cls.vocal = Team.objects.create(name='Vocal', church=cls.church)
        cls.other_team = Team.objects.create(name='Equipe privada', church=cls.other_church)
        cls.fn = MinistryFunction.objects.create(name='Bateria', category=MinistryFunction.Category.INSTRUMENT)
        cls.voice = MinistryFunction.objects.create(name='Tenor', category=MinistryFunction.Category.VOCAL)
        cls.leader_link = TeamMember.objects.create(user=cls.leader, team=cls.base, access_level=TeamMember.AccessLevel.LEADER)
        cls.second_link = TeamMember.objects.create(user=cls.second_leader, team=cls.vocal, access_level=TeamMember.AccessLevel.LEADER)
        cls.member_link = TeamMember.objects.create(user=cls.member, team=cls.base)
        cls.member_link.functions.add(cls.fn)
        cls.vocal_link = TeamMember.objects.create(user=cls.member, team=cls.vocal)
        cls.vocal_link.functions.add(cls.voice)
        cls.other_link = TeamMember.objects.create(user=cls.other, team=cls.other_team)
        cls.other_link.functions.add(cls.fn)
        cls.inactive_link = TeamMember.objects.create(user=cls.inactive, team=cls.base, is_active=False)
        cls.inactive_link.functions.add(cls.voice)
        start = timezone.now() + timedelta(days=5)
        end = start + timedelta(hours=2)
        cls.event = Event.objects.create(team=cls.base, title='Culto publicado', event_type=Event.EventType.SERVICE, start_at=start, end_at=end, is_published=True)
        cls.event.additional_teams.add(cls.vocal)
        cls.draft = Event.objects.create(team=cls.base, title='Rascunho protegido', event_type=Event.EventType.SERVICE, start_at=start, end_at=end)
        cls.other_event = Event.objects.create(team=cls.other_team, title='Culto privado', event_type=Event.EventType.SERVICE, start_at=start, end_at=end, is_published=True)
        cls.assignment = EventAssignment.objects.create(event=cls.event, member=cls.member_link, function=cls.fn)
        cls.vocal_assignment = EventAssignment.objects.create(event=cls.event, member=cls.vocal_link, function=cls.voice)
        cls.other_assignment = EventAssignment.objects.create(event=cls.other_event, member=cls.other_link, function=cls.fn)
        cls.song = Song.objects.create(team=cls.base, title='Musica compartilhada')
        cls.other_song = Song.objects.create(team=cls.other_team, title='Musica privada')
        cls.item = EventSong.objects.create(event=cls.event, song=cls.song, position=1)
        cls.notice = EventUpdateNotice.objects.create(recipient=cls.member, event=cls.event, kind=EventUpdateNotice.Kind.EVENT, message='Aviso pessoal')
        date = timezone.localdate() + timedelta(days=10)
        cls.period = Unavailability.objects.create(member=cls.other_link, start_date=date, end_date=date)

    def url(self, name, *args):
        return reverse('painel:' + name, args=args)

    def test_anonymous_cannot_read_event_or_library(self):
        for url in (self.url('event_detail', self.event.pk), self.url('song_list')):
            self.assertEqual(self.client.get(url).status_code, 302)

    def test_other_church_cannot_read_or_modify_event(self):
        self.client.force_login(self.other)
        url = self.url('event_detail', self.event.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'member': self.other_link.pk, 'function': self.fn.pk}).status_code, 404)
        self.assertEqual(self.client.get(self.url('repertoire', self.event.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url('assignment_remove', self.assignment.pk)).status_code, 404)
        self.assertTrue(EventAssignment.objects.filter(pk=self.assignment.pk).exists())

    def test_member_can_read_published_event_but_not_draft_or_mutate(self):
        self.client.force_login(self.member)
        url = self.url('event_detail', self.event.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context['can_manage_assignments'])
        self.assertEqual(self.client.get(self.url('event_detail', self.draft.pk)).status_code, 404)
        self.assertEqual(self.client.post(url, {'member': self.member_link.pk, 'function': self.fn.pk}).status_code, 403)
        self.assertEqual(self.client.post(self.url('assignment_remove', self.assignment.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url('event_publish', self.draft.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url('event_remove', self.event.pk), {'operation': 'cancel'}).status_code, 404)
        self.assertEqual(self.client.post(self.url('repertoire_remove', self.event.pk, self.item.pk)).status_code, 404)
        self.assertTrue(EventSong.objects.filter(pk=self.item.pk).exists())

    def test_secondary_leader_only_manages_own_team_assignments(self):
        self.client.force_login(self.second_leader)
        self.assertEqual(self.client.post(self.url('assignment_remove', self.assignment.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url('event_remove', self.event.pk), {'operation': 'cancel'}).status_code, 404)
        self.assertEqual(self.client.get(self.url('event_edit', self.event.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url('assignment_remove', self.vocal_assignment.pk)).status_code, 302)
        self.assertFalse(EventAssignment.objects.filter(pk=self.vocal_assignment.pk).exists())
        self.assertTrue(EventAssignment.objects.filter(pk=self.assignment.pk).exists())

    def test_member_can_read_library_but_cannot_open_add_form(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url('song_list'))
        self.assertContains(response, self.song.title)
        self.assertNotContains(response, self.other_song.title)
        url = self.url('repertoire_add_from_library', self.song.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'event': self.event.pk}).status_code, 404)
        self.assertEqual(self.client.get(self.url('song_edit', self.song.pk)).status_code, 403)

    def test_shared_library_leader_can_open_form_but_not_other_church(self):
        self.client.force_login(self.second_leader)
        self.assertEqual(self.client.get(self.url('repertoire_add_from_library', self.song.pk)).status_code, 200)
        self.assertEqual(self.client.get(self.url('repertoire_add_from_library', self.other_song.pk)).status_code, 404)

    def test_inactive_membership_hidden_in_direct_details(self):
        self.client.force_login(self.member)
        url = self.url('member_manage', self.inactive.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.leader)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([m.pk for m in response.context['memberships']], [self.inactive_link.pk])

    def test_cannot_see_other_church_member_details(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.client.get(self.url('member_manage', self.other.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.url('member_edit', self.other_link.pk)).status_code, 404)

    def test_leader_cannot_promote_member_by_forged_post(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.url('member_edit', self.member_link.pk), {
            'user': self.member.pk, 'functions': [self.fn.pk], 'is_active': 'on',
            'access_level': TeamMember.AccessLevel.LEADER,
        })
        self.assertEqual(response.status_code, 302)
        self.member_link.refresh_from_db()
        self.assertEqual(self.member_link.access_level, TeamMember.AccessLevel.MEMBER)
        self.assertEqual(self.client.get(self.url('member_edit', self.leader_link.pk)).status_code, 403)

    def test_personal_responses_notices_and_availability_are_isolated(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(self.url('assignment_response', self.assignment.pk), {'status': EventAssignment.Status.CONFIRMED}).status_code, 404)
        self.assertEqual(self.client.post(self.url('notification_read', self.assignment.pk)).status_code, 404)
        self.assertEqual(self.client.post(self.url('update_notice_read', self.notice.pk)).status_code, 404)
        self.notice.refresh_from_db()
        self.assertIsNone(self.notice.read_at)
        self.assertFalse(AssignmentNoticeRead.objects.filter(assignment=self.assignment).exists())
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(self.url('availability_remove', self.period.pk)).status_code, 404)
        self.assertTrue(Unavailability.objects.filter(pk=self.period.pk).exists())

    def test_mutations_require_post_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.leader)
        for url in (self.url('event_publish', self.draft.pk), self.url('assignment_remove', self.assignment.pk), self.url('repertoire_remove', self.event.pk, self.item.pk)):
            self.assertEqual(client.get(url).status_code, 405)
            self.assertEqual(client.post(url).status_code, 403)
        self.draft.refresh_from_db()
        self.assertFalse(self.draft.is_published)
        self.assertTrue(EventAssignment.objects.filter(pk=self.assignment.pk).exists())
        self.assertTrue(EventSong.objects.filter(pk=self.item.pk).exists())

    def test_django_admin_requires_superuser_even_for_staff(self):
        url = reverse('admin:index')
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.logout()
        response = self.client.post(reverse('admin:login'), {'username': self.staff.username, 'password': 'Test-only-873!', 'next': url})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)
