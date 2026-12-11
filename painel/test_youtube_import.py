"""Authorization, CSRF, and non-mutating preview tests for the YouTube importer."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from equipe.models import Team, TeamMember
from igrejas.models import Church
from musicas.models import Song
from .youtube_metadata import YouTubeUnavailable, YouTubeServiceError


class YouTubeImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username="youtube_admin", password="test-only-123!")
        cls.leader = users.create_user(username="youtube_leader")
        cls.member = users.create_user(username="youtube_member")
        cls.church = Church.objects.create(name="Igreja YouTube")
        cls.team = Team.objects.create(church=cls.church, name="Louvor")
        cls.other = Team.objects.create(church=Church.objects.create(name="Outra igreja"), name="Outra equipe")
        TeamMember.objects.create(team=cls.team, user=cls.leader, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(team=cls.team, user=cls.member)
        cls.song = Song.objects.create(team=cls.team, title="Original", artist="Artista original")
        cls.video = "https://www.youtube.com/watch?v=AbCdEfGhI_1"
        cls.metadata = {"url": cls.video, "title": "Título do vídeo", "channel": "Canal de teste"}

    def endpoint(self, team=None):
        return reverse("painel:youtube_preview", args=[(team or self.team).pk])

    @patch("painel.youtube_views.lookup_video")
    def test_anonymous_and_member_are_denied(self, lookup):
        self.assertEqual(self.client.post(self.endpoint(), {"url": self.video}).status_code, 302)
        self.client.force_login(self.member)
        self.assertEqual(self.client.post(self.endpoint(), {"url": self.video}).status_code, 403)
        lookup.assert_not_called()

    @patch("painel.youtube_views.lookup_video")
    def test_leader_cannot_use_foreign_team(self, lookup):
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.endpoint(self.other), {"url": self.video}).status_code, 404)
        lookup.assert_not_called()

    @patch("painel.youtube_views.lookup_video")
    def test_get_is_rejected_and_post_requires_csrf(self, lookup):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.leader)
        self.assertEqual(client.get(self.endpoint()).status_code, 405)
        self.assertEqual(client.post(self.endpoint(), {"url": self.video}).status_code, 403)
        lookup.assert_not_called()

    @patch("painel.youtube_views.lookup_video")
    def test_preview_with_valid_csrf_does_not_save_or_overwrite_music(self, lookup):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.leader)
        page = client.get(reverse("painel:song_create", args=[self.team.pk]))
        self.assertEqual(page.status_code, 200)
        token = client.cookies["csrftoken"].value
        lookup.return_value = self.metadata
        response = client.post(self.endpoint(), {"url": self.video}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), self.metadata)
        self.assertIn("no-store", response["Cache-Control"])
        lookup.assert_called_once_with(self.video)
        self.song.refresh_from_db()
        self.assertEqual((self.song.title, self.song.artist, self.song.youtube_url), ("Original", "Artista original", ""))
        self.assertEqual(Song.objects.count(), 1)

    @patch("painel.youtube_views.lookup_video")
    def test_admin_can_preview_for_other_active_team(self, lookup):
        self.client.force_login(self.admin)
        lookup.return_value = self.metadata
        self.assertEqual(self.client.post(self.endpoint(self.other), {"url": self.video}).json(), self.metadata)

    @patch("painel.youtube_metadata.requests.get")
    def test_invalid_video_link_is_rejected_before_provider_request(self, get):
        self.client.force_login(self.leader)
        response = self.client.post(self.endpoint(), {"url": "https://example.com/video"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())
        get.assert_not_called()

    @patch("painel.youtube_views.lookup_video")
    def test_unavailable_or_failed_provider_returns_friendly_message(self, lookup):
        self.client.force_login(self.leader)
        for error, status in ((YouTubeUnavailable, 422), (YouTubeServiceError, 502)):
            lookup.side_effect = error
            response = self.client.post(self.endpoint(), {"url": self.video})
            self.assertEqual(response.status_code, status)
            self.assertIn("manualmente", response.json()["error"])
        self.assertEqual(Song.objects.count(), 1)

    def test_create_and_edit_pages_have_import_and_manual_chord_fields(self):
        self.client.force_login(self.leader)
        for url in (reverse("painel:song_create", args=[self.team.pk]), reverse("painel:song_edit", args=[self.song.pk])):
            response = self.client.get(url)
            self.assertContains(response, "Importar do YouTube")
            self.assertContains(response, self.endpoint())
            self.assertContains(response, 'name="youtube_url"', count=1)
            self.assertContains(response, 'name="chord_url"', count=1)
            self.assertContains(response, "data-reference-search")

    def test_save_remains_manual_even_if_youtube_is_unavailable(self):
        self.client.force_login(self.leader)
        response = self.client.post(reverse("painel:song_create", args=[self.team.pk]), {
            "title": "Nova música", "artist": "Artista informado", "youtube_url": self.video,
            "chord_url": "https://www.cifraclub.com.br/exemplo/", "is_active": "on",
        })
        self.assertRedirects(response, reverse("painel:song_list"), fetch_redirect_response=False)
        song = Song.objects.get(title="Nova música")
        self.assertEqual(song.youtube_url, self.video)
        self.assertEqual(song.chord_url, "https://www.cifraclub.com.br/exemplo/")
