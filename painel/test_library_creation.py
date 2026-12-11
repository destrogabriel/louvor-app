"""Library creation UI and existing authorization; run with config.test_settings."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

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

    def test_create_and_edit_forms_hide_internal_chord_fields(self):
        self.client.force_login(self.leader)
        song = Song.objects.create(team=self.base_x, title="Musica existente",
                                   chord_key="C", chord_text="[C] [G/B]")
        for url in (self.create_url(self.base_x), reverse("painel:song_edit", args=[song.pk])):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("chord_key", response.context["form"].fields)
            self.assertNotIn("chord_text", response.context["form"].fields)
            self.assertNotContains(response, 'name="chord_key"')
            self.assertNotContains(response, 'name="chord_text"')
            self.assertContains(response, 'name="chord_url"')
            self.assertContains(response, 'name="original_key"')
            self.assertContains(response, 'name="bpm"')

    def test_creation_ignores_internal_chord_fields_in_post(self):
        self.client.force_login(self.leader)
        data = dict(self.song_data(), chord_key="Bb", chord_text="[Bb] [F/A] [Gm7]")
        response = self.client.post(self.create_url(self.base_x), data)
        self.assertRedirects(response, self.library_url, fetch_redirect_response=False)
        song = Song.objects.get(title=data["title"])
        self.assertEqual(song.chord_key, "")
        self.assertEqual(song.chord_text, "")
        self.assertEqual(song.original_key, "D")

    def test_edit_preserves_previously_saved_internal_chord(self):
        self.client.force_login(self.leader)
        song = Song.objects.create(team=self.base_x, title="Musica existente",
                                   chord_key="Bb", chord_text="[Bb] [F/A] [Gm7]")
        data = dict(self.song_data(title="Musica atualizada"),
                    chord_url="https://www.cifraclub.com.br/exemplo/", bpm="72")
        response = self.client.post(reverse("painel:song_edit", args=[song.pk]), data)
        self.assertRedirects(response, self.library_url, fetch_redirect_response=False)
        song.refresh_from_db()
        self.assertEqual(song.chord_key, "Bb")
        self.assertEqual(song.chord_text, "[Bb] [F/A] [Gm7]")
        self.assertEqual(song.title, "Musica atualizada")
        self.assertEqual(song.chord_url, data["chord_url"])
        self.assertEqual(song.bpm, 72)

    def test_edit_ignores_attempt_to_override_saved_internal_chord(self):
        self.client.force_login(self.leader)
        song = Song.objects.create(team=self.base_x, title="Musica existente",
                                   chord_key="C", chord_text="[C]")
        data = dict(self.song_data(title=song.title), chord_key="H", chord_text="x" * 20001)
        response = self.client.post(reverse("painel:song_edit", args=[song.pk]), data)
        self.assertRedirects(response, self.library_url, fetch_redirect_response=False)
        song.refresh_from_db()
        self.assertEqual(song.chord_key, "C")
        self.assertEqual(song.chord_text, "[C]")

    def test_member_cannot_submit_internal_chord(self):
        self.client.force_login(self.member)
        response = self.client.post(self.create_url(self.vocal), dict(self.song_data(), chord_key="C", chord_text="[C]"))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Song.objects.exists())

    def test_song_form_offers_user_initiated_reference_searches(self):
        self.client.force_login(self.leader)
        response = self.client.get(self.create_url(self.base_x))
        self.assertContains(response, "data-reference-search")
        self.assertContains(response, 'name="youtube_url"', count=1)
        self.assertContains(response, 'name="chord_url"', count=1)
        self.assertContains(response, 'data-reference-type="video"', count=1)
        self.assertContains(response, 'data-reference-type="chord"', count=1)
        self.assertContains(response, "Buscar no Cifra Club")
        self.assertContains(response, "Buscar no YouTube")
        self.assertNotContains(response, "Buscar videoaula")
        self.assertNotContains(response, "Encontrar cifra e vídeo")
        self.assertNotContains(response, "Importar do YouTube")
        self.assertNotContains(response, "louvor_youtube_import.js")
        html = response.content.decode()
        self.assertLess(html.index('name="youtube_url"'), html.index('data-reference-type="video"'))
        self.assertLess(html.index('data-reference-type="video"'), html.index('name="chord_url"'))
        self.assertLess(html.index('name="chord_url"'), html.index('data-reference-type="chord"'))
        self.assertFalse(Song.objects.exists())

    def test_manual_reference_links_are_saved_without_import(self):
        self.client.force_login(self.leader)
        video = "https://www.youtube.com/watch?v=AbCdEfGhI_1"
        chord = "https://www.cifraclub.com.br/exemplo/"
        response = self.client.post(self.create_url(self.base_x), dict(
            self.song_data(), youtube_url=video, chord_url=chord))
        self.assertRedirects(response, self.library_url, fetch_redirect_response=False)
        song = Song.objects.get(title=self.song_data()["title"])
        self.assertEqual(song.youtube_url, video)
        self.assertEqual(song.chord_url, chord)

    def test_edit_form_keeps_existing_values_and_inline_searches(self):
        self.client.force_login(self.leader)
        song = Song.objects.create(team=self.base_x, title="Musica existente", artist="Artista existente",
                                   youtube_url="https://youtu.be/AbCdEfGhI_1",
                                   chord_url="https://www.cifraclub.com.br/exemplo/")
        response = self.client.get(reverse("painel:song_edit", args=[song.pk]))
        self.assertContains(response, 'data-reference-type="video"', count=1)
        self.assertContains(response, 'data-reference-type="chord"', count=1)
        self.assertContains(response, f'value="{song.youtube_url}"')
        self.assertContains(response, f'value="{song.chord_url}"')
        self.assertContains(response, f'value="{song.title}"')
        self.assertContains(response, f'value="{song.artist}"')
        self.assertNotContains(response, "Importar do YouTube")

    def test_removed_youtube_import_endpoint_is_not_routable(self):
        self.client.force_login(self.leader)
        with self.assertRaises(NoReverseMatch):
            reverse("painel:youtube_preview", args=[self.base_x.pk])
        self.assertEqual(self.client.post(f"/equipes/{self.base_x.pk}/musicas/youtube/", {
            "url": "https://youtu.be/AbCdEfGhI_1"}).status_code, 404)

    def test_library_links_use_safe_urls_and_search_fallbacks(self):
        from .music_references import reference_links
        song = Song.objects.create(team=self.base_x, title="Busca teste", artist="Artista teste", youtube_url="javascript:alert(1)")
        self.client.force_login(self.member)
        response = self.client.get(self.library_url)
        refs = reference_links(song.title, song.artist)
        self.assertContains(response, refs["chord"])
        self.assertContains(response, refs["video"])
        self.assertNotContains(response, 'href="javascript:')
