"""Stage view regression tests. Run with config.test_settings."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from equipe.models import Team, TeamMember
from escalas.models import Event
from igrejas.models import Church
from musicas.models import EventSong, Song
from .repertoire_views import safe_music_url


@override_settings(LOUVOR_MUSICIAN_MODE_ENABLED=True)
class MusicianModeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.member = users.create_user(username="stage-member")
        cls.leader = users.create_user(username="stage-leader")
        cls.foreign_user = users.create_user(username="stage-foreign")
        cls.unlinked = users.create_user(username="stage-unlinked")
        church = Church.objects.create(name="Igreja palco")
        foreign = Church.objects.create(name="Igreja externa")
        cls.team = Team.objects.create(name="Louvor", church=church)
        cls.other_team = Team.objects.create(name="Outra equipe", church=foreign)
        TeamMember.objects.create(user=cls.member, team=cls.team)
        TeamMember.objects.create(user=cls.leader, team=cls.team, access_level=TeamMember.AccessLevel.LEADER)
        TeamMember.objects.create(user=cls.foreign_user, team=cls.other_team)
        start = timezone.now() + timedelta(days=2)
        cls.event = Event.objects.create(team=cls.team, title="Culto palco", event_type=Event.EventType.SERVICE,
            start_at=start, end_at=start + timedelta(hours=2), is_published=True, notes="Nota administrativa privada")
        cls.draft = Event.objects.create(team=cls.team, title="Culto rascunho", event_type=Event.EventType.SERVICE,
            start_at=start, end_at=start + timedelta(hours=2), is_published=False)
        cls.empty = Event.objects.create(team=cls.team, title="Culto vazio", event_type=Event.EventType.SERVICE,
            start_at=start, end_at=start + timedelta(hours=2), is_published=True)
        cls.song_a = Song.objects.create(team=cls.team, title="Z - primeira", original_key="C", bpm=72,
            chord_url="https://example.test/cifra", youtube_url="https://example.test/audio", notes="Nota privada da biblioteca")
        cls.song_b = Song.objects.create(team=cls.team, title="A - segunda", original_key="G")
        cls.private_song = Song.objects.create(team=cls.other_team, title="Música privada externa")
        cls.item_a = EventSong.objects.create(event=cls.event, song=cls.song_a, position=1, execution_key="D", notes="Começar suave")
        cls.item_b = EventSong.objects.create(event=cls.event, song=cls.song_b, position=2)
        EventSong.objects.create(event=cls.draft, song=cls.song_a, position=1)

    def url(self, event=None):
        return reverse("painel:musician_mode", args=[(event or self.event).pk])

    def test_stage_uses_repertoire_order_and_execution_key(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item.pk for item in response.context["items"]], [self.item_a.pk, self.item_b.pk])
        self.assertEqual([item.performance_key for item in response.context["items"]], ["D", "G"])
        self.assertContains(response, "72 <small>BPM</small>")
        self.assertContains(response, "Começar suave")
        self.assertContains(response, self.song_a.chord_url)
        self.assertNotContains(response, self.event.notes)
        self.assertNotContains(response, self.song_a.notes)
        self.assertIn("no-store", response["Cache-Control"])

    def test_stage_requires_auth_and_readable_event(self):
        self.assertEqual(self.client.get(self.url()).status_code, 302)
        for user in (self.foreign_user, self.unlinked):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url()).status_code, 404)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url(self.draft)).status_code, 404)
        self.client.force_login(self.leader)
        self.assertContains(self.client.get(self.url(self.draft)), "Repertório em rascunho")

    def test_stage_is_read_only(self):
        self.client.force_login(self.leader)
        self.assertEqual(self.client.post(self.url(), {"execution_key": "F"}).status_code, 405)
        self.item_a.refresh_from_db()
        self.assertEqual(self.item_a.execution_key, "D")
        self.assertEqual(EventSong.objects.filter(event=self.event).count(), 2)

    def test_stage_ignores_invalid_cross_church_repertoire_link(self):
        # Simulate a legacy record that bypassed model clean.
        EventSong.objects.create(event=self.event, song=self.private_song, position=3)
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        self.assertNotContains(response, self.private_song.title)
        self.assertEqual(len(response.context["items"]), 2)

    def test_stage_links_in_repertoire_and_event_and_empty_state(self):
        self.client.force_login(self.member)
        for name in ("repertoire", "event_detail"):
            response = self.client.get(reverse("painel:" + name, args=[self.event.pk]))
            self.assertContains(response, f'href="{self.url()}"')
        response = self.client.get(self.url(self.empty))
        self.assertContains(response, "Repertório em preparação")
        self.assertNotContains(response, "data-stage-controls")

    def test_invalid_links_not_rendered_and_notes_are_escaped(self):
        Song.objects.filter(pk=self.song_a.pk).update(chord_url="javascript:alert(1)")
        EventSong.objects.filter(pk=self.item_a.pk).update(notes="<script>alert(1)</script>")
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        self.assertNotContains(response, 'href="javascript:')
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        for value in ("javascript:alert(1)", "data:text/html,x", "//example.test", "https://", "https://[", "https://example.test/\n"):
            self.assertEqual(safe_music_url(value), "")
        self.assertEqual(safe_music_url("https://example.test/cifra"), "https://example.test/cifra")

    def test_stage_exposes_authorized_chord_and_both_keys(self):
        Song.objects.filter(pk=self.song_a.pk).update(chord_key="C", chord_text="[C] [G/B] [Am7]")
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        self.assertContains(response, 'data-chord-key="C"')
        self.assertContains(response, 'data-performance-key="D"')
        self.assertContains(response, '[C] [G/B] [Am7]')
        self.assertContains(response, 'data-song-bpm="72"')
        self.assertIn("no-store", response["Cache-Control"])

    def test_chord_text_is_escaped(self):
        Song.objects.filter(pk=self.song_a.pk).update(chord_key="C", chord_text='[C] <img src=x onerror="alert(1)">')
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        self.assertContains(response, '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;')
        self.assertNotContains(response, '<img src=x')

    def test_chord_text_does_not_cross_church_scope(self):
        Song.objects.filter(pk=self.private_song.pk).update(chord_key="G", chord_text="[G] CIFRA-EXTERNA-PRIVADA")
        EventSong.objects.create(event=self.event, song=self.private_song, position=3)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(self.url()), "CIFRA-EXTERNA-PRIVADA")
        self.client.force_login(self.foreign_user)
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_stage_without_internal_chords_keeps_links_and_metronome(self):
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        self.assertContains(response, 'data-metronome')
        self.assertContains(response, self.song_a.chord_url)
        self.assertNotContains(response, 'data-chord-key=')

    def test_local_stage_tools_cannot_modify_stored_chords(self):
        Song.objects.filter(pk=self.song_a.pk).update(chord_key="C", chord_text="[C] [G/B]")
        self.client.force_login(self.leader)
        response = self.client.post(self.url(), {"chord_key": "D", "chord_text": "[D]"})
        self.assertEqual(response.status_code, 405)
        self.song_a.refresh_from_db()
        self.assertEqual(self.song_a.chord_key, "C")
        self.assertEqual(self.song_a.chord_text, "[C] [G/B]")

    def offline_url(self, event=None):
        return reverse("painel:musician_offline", args=[(event or self.event).pk])

    def test_offline_export_self_contained_and_read_only(self):
        Song.objects.filter(pk=self.song_a.pk).update(chord_key="C", chord_text="[C] [G/B] [Am7]")
        self.client.force_login(self.member)
        response = self.client.get(self.offline_url())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Disposition"].startswith("attachment; filename=\"louvor-"))
        self.assertTrue(response["Content-Disposition"].endswith(".html\""))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertContains(response, "Cópia offline")
        self.assertContains(response, "[C] [G/B] [Am7]")
        self.assertContains(response, 'data-performance-key="D"')
        self.assertContains(response, "Começar suave")
        self.assertContains(response, "<style>")
        self.assertContains(response, "stage-song-change")
        self.assertContains(response, "data-metronome")
        self.assertNotContains(response, '<script src=')
        self.assertNotContains(response, '<link rel="stylesheet"')
        self.assertNotContains(response, 'href="https://')
        self.assertNotContains(response, self.event.notes)
        self.assertNotContains(response, self.song_a.notes)
        self.assertNotContains(response, self.song_a.youtube_url)
        self.assertNotContains(response, self.song_a.chord_url)
        self.assertEqual(self.client.post(self.offline_url(), {}).status_code, 405)
        self.assertEqual(EventSong.objects.filter(event=self.event).count(), 2)

    def test_offline_requires_auth_and_church_scope(self):
        self.assertEqual(self.client.get(self.offline_url()).status_code, 302)
        for user in (self.foreign_user, self.unlinked):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.offline_url()).status_code, 404)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.offline_url()).status_code, 200)
        TeamMember.objects.filter(user=self.member, team=self.team).update(is_active=False)
        self.assertEqual(self.client.get(self.offline_url()).status_code, 404)

    def test_offline_excludes_draft_cancelled_and_empty(self):
        self.client.force_login(self.leader)
        for event in (self.draft, self.empty):
            self.assertEqual(self.client.get(self.offline_url(event)).status_code, 404)
            self.assertNotContains(self.client.get(self.url(event)), self.offline_url(event))
        Event.objects.filter(pk=self.event.pk).update(status=Event.Status.CANCELLED)
        self.assertEqual(self.client.get(self.offline_url()).status_code, 404)
        self.assertNotContains(self.client.get(self.url()), self.offline_url())

    def test_offline_export_link_for_published_repertoire(self):
        self.client.force_login(self.member)
        self.assertContains(self.client.get(self.url()), f'href="{self.offline_url()}"')
        self.assertContains(self.client.get(self.url()), "a cópia não é protegida pelo login")

    def test_offline_cross_church_legacy_link_not_exported(self):
        Song.objects.filter(pk=self.private_song.pk).update(chord_key="C", chord_text="[C] CONTEUDO-PRIVADO-EXTERNO")
        EventSong.objects.create(event=self.event, song=self.private_song, position=3)
        self.client.force_login(self.member)
        response = self.client.get(self.offline_url())
        self.assertNotContains(response, self.private_song.title)
        self.assertNotContains(response, "CONTEUDO-PRIVADO-EXTERNO")

    def test_offline_escapes_user_content_and_hashes_inline_scripts(self):
        import base64
        import hashlib
        import re
        Song.objects.filter(pk=self.song_a.pk).update(chord_key="C", chord_text='[C] </script><img src=x onerror="alert(1)">')
        self.client.force_login(self.member)
        response = self.client.get(self.offline_url())
        self.assertContains(response, "&lt;/script&gt;&lt;img")
        self.assertNotContains(response, '<img src=x')
        policy = response["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("form-action 'none'", policy)
        scripts = re.findall(r"<script>(.*?)</script>", response.content.decode("utf-8"), flags=re.S)
        self.assertEqual(len(scripts), 2)
        for source in scripts:
            digest = base64.b64encode(hashlib.sha256(source.encode("utf-8")).digest()).decode("ascii")
            self.assertIn("'sha256-" + digest + "'", policy)

    def test_online_search_fallbacks_without_overriding_saved_references(self):
        from .music_references import reference_links
        self.client.force_login(self.member)
        response = self.client.get(self.url())
        fallback = reference_links(self.song_b.title, self.song_b.artist)
        self.assertContains(response, fallback["chord"])
        self.assertContains(response, fallback["video"])
        self.assertContains(response, self.song_a.youtube_url)
        self.assertContains(response, self.song_a.chord_url)
        self.assertContains(response, "Buscar videoaula")

    def test_online_reference_search_encodes_title_and_artist(self):
        from urllib.parse import parse_qs, urlsplit
        from .music_references import reference_links
        title, artist = "Pão & Vida / <teste>", "Grupo #1"
        urls = reference_links(title, artist)
        self.assertEqual(urlsplit(urls["chord"]).hostname, "www.google.com")
        self.assertEqual(parse_qs(urlsplit(urls["chord"]).query)["q"], [f"site:cifraclub.com.br {title} {artist} cifra"])
        self.assertEqual(urlsplit(urls["video"]).hostname, "www.youtube.com")
        self.assertEqual(parse_qs(urlsplit(urls["video"]).query)["search_query"], [f"{title} {artist}"])

    @override_settings(LOUVOR_MUSICIAN_MODE_ENABLED=False)
    def test_disabled_stage_links_hidden_but_repertoire_available(self):
        self.client.force_login(self.member)
        repertoire_url = reverse("painel:repertoire", args=[self.event.pk])
        for name in ("event_detail", "repertoire"):
            response = self.client.get(reverse("painel:" + name, args=[self.event.pk]))
            self.assertContains(response, self.song_a.title)
            self.assertNotContains(response, self.url())
            self.assertNotContains(response, "Abrir modo músico")
        response = self.client.get(repertoire_url)
        self.assertContains(response, self.song_a.youtube_url)
        self.assertContains(response, self.song_a.chord_url)
        self.assertContains(response, "Tom: D")
        self.assertEqual(EventSong.objects.filter(event=self.event).count(), 2)

    @override_settings(LOUVOR_MUSICIAN_MODE_ENABLED=False)
    def test_disabled_stage_redirects_only_authorized_readers(self):
        self.assertEqual(self.client.get(self.url()).status_code, 302)
        for user in (self.foreign_user, self.unlinked):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url()).status_code, 404)
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.url(self.draft)).status_code, 404)
        response = self.client.get(self.url())
        self.assertRedirects(response, reverse("painel:repertoire", args=[self.event.pk]))
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(self.client.post(self.url(), {}).status_code, 405)

    @override_settings(LOUVOR_MUSICIAN_MODE_ENABLED=False)
    def test_disabled_stage_offline_export_unavailable(self):
        for user in (self.member, self.leader):
            self.client.force_login(user)
            response = self.client.get(self.offline_url())
            self.assertEqual(response.status_code, 404)
            self.assertFalse(response.has_header("Content-Disposition"))

    @override_settings(LOUVOR_MUSICIAN_MODE_ENABLED=False)
    def test_disabled_stage_legacy_chords_remain_readable_and_escaped(self):
        Song.objects.filter(pk=self.song_a.pk).update(
            chord_key="C", chord_text='[C] <img src=x onerror="alert(1)">', chord_url=""
        )
        self.client.force_login(self.member)
        response = self.client.get(reverse("painel:repertoire", args=[self.event.pk]))
        self.assertContains(response, "Consultar cifra salva")
        self.assertContains(response, "Buscar no Cifra Club")
        self.assertContains(response, '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;')
        self.assertNotContains(response, '<img src=x')
        self.assertNotContains(response, 'data-metronome')
