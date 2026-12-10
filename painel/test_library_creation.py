"""Library creation UI and existing authorization; run with config.test_settings."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from equipe.models import Team, TeamMember
from igrejas.models import Church
from musicas.models import Song


class LibraryCreationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="library_admin", password="Library-test-123!")
        cls.leader = users.create_user(username="library_leader")
        cls.member = users.create_user(username="library_member")
        cls.church = Church.objects.create(name="Igreja Alpha")
        cls.other_church = Church.objects.create(name="Igreja Beta")
        cls.base_x = Team.objects.create(church=cls.church, name="Base X")
        cls.base_y = Team.objects.create(church=cls.church, name="Base Y")
        cls.vocal = Team.objects.create(church=cls.church, name="Louvor")
        cls.foreign_team = Team.objects.create(church=cls.other_church, name="Equipe Beta")
        for team in (cls.base_x, cls.base_y):
            TeamMember.objects.create(user=cls.leader, team=team, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.member, team=cls.vocal)
        cls.library_url = reverse("painel:song_list")

    def create_url(self, team):
        return reverse("painel:song_create", args=[team.pk])

    def song_data(self, title="Cancao de teste"):
        return {"title": title, "artist": "Artista teste", "original_key": "D", "is_active": "on"}

    def test_one_church_direct_link_even_with_several_teams(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.library_url)
        self.assertEqual(response.context["library_choices"], [self.base_x])
        self.assertContains(response, f'href="{self.create_url(self.base_x)}"')
        self.assertNotContains(response, "Selecione a equipe")
        self.assertNotContains(response, "Selecione a igreja")
        self.assertNotContains(response, f'href="{self.create_url(self.base_y)}"')

    def test_admin_has_one_choice_per_church(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.library_url)
        self.assertEqual(response.context["library_choices"], [self.base_x, self.foreign_team])
        self.assertContains(response, "Selecione a igreja")
        self.assertNotContains(response, "Selecione a equipe")
        for team in (self.base_x, self.foreign_team):
            self.assertContains(response, f'href="{self.create_url(team)}"')
        self.assertNotContains(response, f'href="{self.create_url(self.base_y)}"')

    def test_create_form_shows_library_not_origin_team(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.create_url(self.base_x))
        self.assertContains(response, "Biblioteca: Igreja Alpha")
        self.assertNotContains(response, "Equipe responsável pelo cadastro")
        self.assertNotIn("team", response.context["form"].fields)

    def test_created_song_visible_to_member_of_another_team_in_church(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.create_url(self.base_x), self.song_data())
        self.assertRedirects(response, self.library_url, fetch_redirect_response=False)
        self.assertTrue(Song.objects.filter(team=self.base_x, title="Cancao de teste").exists())
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.library_url), "Cancao de teste")

    def test_duplicate_across_teams_rejected(self):
        Song.objects.create(team=self.vocal, title="CANCAO DE TESTE", artist="ARTISTA TESTE")
        self.client.force_login(self.leader)
        response = self.client.post(self.create_url(self.base_x), self.song_data())
        self.assertContains(response, "Esta música já está cadastrada na biblioteca desta igreja.")
        self.assertEqual(Song.objects.count(), 1)

    def test_member_cannot_create_even_with_direct_url(self):
        self.client.force_login(self.member)
        response = self.client.get(self.library_url)
        self.assertEqual(response.context["library_choices"], [])
        self.assertEqual(self.client.get(self.create_url(self.vocal)).status_code, 403)
        self.assertEqual(self.client.post(self.create_url(self.vocal), self.song_data()).status_code, 403)
        self.assertFalse(Song.objects.exists())

    def test_leader_cannot_use_another_church_or_unmanaged_team(self):
        self.client.force_login(self.leader)
        for team in (self.foreign_team, self.vocal):
            self.assertEqual(self.client.post(self.create_url(team), self.song_data()).status_code, 404)
        self.assertFalse(Song.objects.exists())
