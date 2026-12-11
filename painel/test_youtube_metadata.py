"""Provider tests with no network access; also runnable without Django."""
import json
from unittest import TestCase
from unittest.mock import MagicMock, patch

import requests

from .youtube_metadata import (
    OEMBED_URL, MAX_RESPONSE_BYTES, InvalidYouTubeURL, YouTubeUnavailable,
    YouTubeServiceError, canonical_video_url, lookup_video,
)


VIDEO_ID = "AbCdEfGhI_1"
URL = "https://www.youtube.com/watch?v=" + VIDEO_ID


class YouTubeMetadataTests(TestCase):
    def response(self, get, status=200, payload=None, raw=None):
        response = MagicMock()
        response.status_code = status
        response.iter_content.return_value = [raw if raw is not None else json.dumps(payload).encode()]
        get.return_value.__enter__.return_value = response
        return response

    def test_supported_video_links_are_normalized(self):
        for url in (URL, URL + "&list=abc&t=45", f"https://youtu.be/{VIDEO_ID}?si=abc",
                    f"https://m.youtube.com/watch?v={VIDEO_ID}", f"https://music.youtube.com/watch?v={VIDEO_ID}",
                    f"https://www.youtube.com/shorts/{VIDEO_ID}", f"https://youtube.com/live/{VIDEO_ID}",
                    f"https://www.youtube.com/embed/{VIDEO_ID}"):
            with self.subTest(url=url):
                self.assertEqual(canonical_video_url(url), URL)

    @patch("painel.youtube_metadata.requests.get")
    def test_invalid_links_never_trigger_network_access(self, get):
        for url in ("", "file:///etc/passwd", "http://127.0.0.1/", f"https://youtube.com.evil.test/watch?v={VIDEO_ID}",
                    f"https://youtube.com@evil.test/watch?v={VIDEO_ID}", f"https://user@youtube.com/watch?v={VIDEO_ID}",
                    f"https://youtube.com:443/watch?v={VIDEO_ID}", "https://www.youtube.com/playlist?list=abc",
                    "https://youtu.be/invalid", f"{URL}&v={VIDEO_ID}", f"https://youtu.be/{VIDEO_ID}/extra",
                    f"https://youtu.be/{VIDEO_ID}\n?si=abc"):
            with self.subTest(url=url), self.assertRaises(InvalidYouTubeURL):
                lookup_video(url)
        get.assert_not_called()

    @patch("painel.youtube_metadata.requests.get")
    def test_lookup_only_returns_safe_metadata_and_uses_fixed_endpoint(self, get):
        self.response(get, payload={"type": "video", "title": "  Canção\n de teste  ", "author_name": "Canal Teste", "html": "<script>bad()</script>"})
        self.assertEqual(lookup_video(f"https://youtu.be/{VIDEO_ID}?si=tracking"),
                         {"url": URL, "title": "Canção de teste", "channel": "Canal Teste"})
        args, kwargs = get.call_args
        self.assertEqual(args, (OEMBED_URL,))
        self.assertEqual(kwargs["params"], {"url": URL, "format": "json"})
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], (3, 5))

    @patch("painel.youtube_metadata.requests.get")
    def test_unavailable_private_or_restricted_video(self, get):
        for status in (400, 401, 403, 404, 410):
            self.response(get, status=status)
            with self.assertRaises(YouTubeUnavailable):
                lookup_video(URL)

    @patch("painel.youtube_metadata.requests.get")
    def test_redirect_rate_limit_and_server_failure_do_not_follow(self, get):
        for status in (301, 302, 429, 500, 503):
            self.response(get, status=status)
            with self.assertRaises(YouTubeServiceError):
                lookup_video(URL)

    @patch("painel.youtube_metadata.requests.get")
    def test_timeout_is_handled(self, get):
        get.side_effect = requests.Timeout
        with self.assertRaises(YouTubeServiceError):
            lookup_video(URL)

    @patch("painel.youtube_metadata.requests.get")
    def test_invalid_json_and_oversized_payload_are_rejected(self, get):
        for raw in (b"<html>error</html>", b"x" * (MAX_RESPONSE_BYTES + 1)):
            self.response(get, raw=raw)
            with self.assertRaises(YouTubeServiceError):
                lookup_video(URL)

    @patch("painel.youtube_metadata.requests.get")
    def test_missing_title_or_unexpected_type_is_rejected(self, get):
        self.response(get, payload={"type": "video", "author_name": "Canal"})
        with self.assertRaises(YouTubeUnavailable):
            lookup_video(URL)
        for payload in (["bad"], {"type": "rich", "title": "Playlist"}):
            self.response(get, payload=payload)
            with self.assertRaises(YouTubeServiceError):
                lookup_video(URL)

    @patch("painel.youtube_metadata.requests.get")
    def test_missing_channel_and_field_size_limits(self, get):
        self.response(get, payload={"type": "video", "title": "A" * 400, "author_name": None})
        data = lookup_video(URL)
        self.assertEqual(len(data["title"]), 200)
        self.assertEqual(data["channel"], "")
        self.response(get, payload={"type": "video", "title": "Título", "author_name": "B" * 200})
        self.assertEqual(len(lookup_video(URL)["channel"]), 150)
