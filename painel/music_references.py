"""Safe external reference links and user-initiated search URLs."""
from urllib.parse import urlencode, urlsplit


def safe_music_url(value):
    """Only display normal HTTP(S) links, including for legacy song records."""
    if not value or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return ""
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in ("http", "https") and parsed.hostname else ""
    except ValueError:
        return ""


def reference_links(title, artist=""):
    query = " ".join(part.strip() for part in (title or "", artist or "") if part.strip())
    return {
        "chord": "https://www.google.com/search?" + urlencode({"q": "site:cifraclub.com.br " + query + " cifra"}),
        "video": "https://www.youtube.com/results?" + urlencode({"search_query": query}),
        "lesson": "https://www.youtube.com/results?" + urlencode({"search_query": query + " videoaula"}),
    }
