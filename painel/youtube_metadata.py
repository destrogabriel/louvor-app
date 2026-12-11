"""Read public YouTube metadata without scraping, downloading media or API keys."""
import json
import re
from urllib.parse import parse_qs, urlsplit

import requests


OEMBED_URL = "https://www.youtube.com/oembed"
VIDEO_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
MAX_RESPONSE_BYTES = 65536


class InvalidYouTubeURL(ValueError):
    pass


class YouTubeUnavailable(Exception):
    pass


class YouTubeServiceError(Exception):
    pass


def canonical_video_url(value):
    """Accept individual YouTube video links only, discarding tracking parameters."""
    error = "Informe um link válido de um vídeo do YouTube."
    if not isinstance(value, str):
        raise InvalidYouTubeURL(error)
    value = value.strip()
    if not value or len(value) > 2048 or any(ord(c) < 32 or ord(c) == 127 or c.isspace() for c in value):
        raise InvalidYouTubeURL(error)
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if (parsed.scheme not in ("https", "http") or parsed.username is not None
                or parsed.password is not None or parsed.port is not None):
            raise InvalidYouTubeURL(error)
        parts = parsed.path.strip("/").split("/")
        if host == "youtu.be" and len(parts) == 1:
            video_id = parts[0]
        elif host in VIDEO_HOSTS and parsed.path in ("/watch", "/watch/"):
            values = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=50).get("v", [])
            video_id = values[0] if len(values) == 1 else ""
        elif host in VIDEO_HOSTS and len(parts) == 2 and parts[0] in ("shorts", "live", "embed", "v"):
            video_id = parts[1]
        else:
            video_id = ""
    except ValueError as exc:
        raise InvalidYouTubeURL(error) from exc
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise InvalidYouTubeURL(error)
    return f"https://www.youtube.com/watch?v={video_id}"


def _text(value, limit):
    # Metadata is untrusted external text; don't pass through control characters.
    if not isinstance(value, str):
        return ""
    value = "".join(c if ord(c) >= 32 and ord(c) != 127 else " " for c in value)
    return " ".join(value.split())[:limit]


def lookup_video(value):
    url = canonical_video_url(value)
    # The request always goes to a fixed provider, never to the supplied URL.
    # Reject redirects and limit time and response size.
    try:
        with requests.get(OEMBED_URL, params={"url": url, "format": "json"},
                          timeout=(3, 5), allow_redirects=False, stream=True,
                          headers={"Accept": "application/json"}) as response:
            if response.status_code in (400, 401, 403, 404, 410):
                raise YouTubeUnavailable
            if response.status_code != 200:
                raise YouTubeServiceError
            body = bytearray()
            for chunk in response.iter_content(chunk_size=4096):
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise YouTubeServiceError
            data = json.loads(body)
    except (requests.RequestException, ValueError, UnicodeError) as exc:
        raise YouTubeServiceError from exc
    if not isinstance(data, dict) or data.get("type") != "video":
        raise YouTubeServiceError
    title = _text(data.get("title"), 200)
    if not title:
        raise YouTubeUnavailable
    return {"url": url, "title": title, "channel": _text(data.get("author_name"), 150)}
