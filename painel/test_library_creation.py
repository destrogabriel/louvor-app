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

    def test_leader_can_save_internal_chord_in_its_own_key(self):
        self.client.force_login(self.leader)
        data = dict(self.song_data(), chord_key="Bb", chord_text="[Bb] [F/A] [Gm7]")
        response = self.client.post(self.create_url(self.base_x), data)
        self.assertRedirects(response, self.library_url, fetch_redirect_response=False)
        song = Song.objects.get(title=data["title"])
        self.assertEqual(song.chord_key, "Bb")
        self.assertEqual(song.chord_text, data["chord_text"])
        self.assertEqual(song.original_key, "D")

    def test_internal_chord_requires_explicit_key(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.create_url(self.base_x), dict(self.song_data(), chord_text="[C]"))
        self.assertContains(response, "Informe o tom em que a cifra está escrita.")
        self.assertFalse(Song.objects.exists())

    def test_invalid_chord_key_is_rejected(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.create_url(self.base_x), dict(self.song_data(), chord_key="H", chord_text="[C]"))
        self.assertContains(response, "Informe um tom válido")
        self.assertFalse(Song.objects.exists())

    def test_chord_text_has_server_side_length_limit(self):
        self.client.force_login(self.leader)
        response = self.client.post(self.create_url(self.base_x), dict(self.song_data(), chord_key="C", chord_text="x" * 20001))
        self.assertEqual(response.status_code, 200)
        self.assertIn("chord_text", response.context["form"].errors)
        self.assertFalse(Song.objects.exists())

    def test_member_cannot_submit_internal_chord(self):
        self.client.force_login(self.member)
        response = self.client.post(self.create_url(self.vocal), dict(self.song_data(), chord_key="C", chord_text="[C]"))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Song.objects.exists())

    def test_song_form_offers_user_initiated_reference_searches(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.create_url(self.base_x))
        self.assertContains(response, "data-reference-search")
        self.assertContains(response, "Buscar no Cifra Club")
        self.assertContains(response, "Buscar no YouTube")
        self.assertContains(response, "Buscar videoaula")
        self.assertFalse(Song.objects.exists())

    def test_library_links_use_safe_urls_and_search_fallbacks(self):
        from .music_references import reference_links
        song = Song.objects.create(team=self.base_x, title="Busca teste", artist="Artista teste", youtube_url="javascript:alert(1)")
        self.client.force_login(self.member)
        response = self.client.get(self.library_url)
        refs = reference_links(song.title, song.artist)
        self.assertContains(response, refs["chord"])
        self.assertContains(response, refs["video"])
        self.assertNotContains(response, 'href="javascript:')
