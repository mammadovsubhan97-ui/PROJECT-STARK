"""Build search and video destinations. This module does not open a browser."""

import json
import re
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SEARCH_GOOGLE_TOOL = {
    "name": "search_google",
    "description": (
        "Opens a Google search for the owner's topic in Google Chrome after computer control is allowed. "
        "Pass the topic in the language he used. Do not pass a URL. "
        "The tool only opens the search page. It does not read or list the results."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {"type": "STRING", "description": "The topic to search for."},
        },
        "required": ["query"],
    },
}

SEARCH_YOUTUBE_TOOL = {
    "name": "search_youtube",
    "description": (
        "Opens a YouTube search for videos, tutorials, songs, or other content in Google Chrome "
        "after computer control is allowed. Pass the topic in the language he used. Do not pass a URL. "
        "The tool only opens the search page. It does not choose a video."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "query": {"type": "STRING", "description": "The video topic to search for."},
        },
        "required": ["query"],
    },
}

PLAY_YOUTUBE_TOOL = {
    "name": "play_youtube_video",
    "description": (
        "Opens one verified YouTube video page in Google Chrome after computer control is allowed. "
        "Pass the exact video title he named, or the exact title read from an authorized screenshot. "
        "Do not pass a URL, a number, or a position such as first or second. "
        "A retrieved list is not the order on screen. If the title does not match one verified video id, ask instead of opening. "
        "Opening the page is not the same as the video playing."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "title": {"type": "STRING", "description": "The exact video title to verify. Not a URL or a position."},
        },
        "required": ["title"],
    },
}

INTERNET_TOOLS = frozenset({"search_google", "search_youtube", "play_youtube_video"})

_MAX_BYTES = 1_500_000
_TIMEOUT = 8
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_POSITION = re.compile(
    r"^(?:the\s+)?(?:first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|\d+)(?:\s+(?:one|video|result))?$",
    re.IGNORECASE,
)


def clean_query(value: str) -> str:
    raw = value or ""
    if any(ord(ch) < 32 for ch in raw):
        return ""
    text = " ".join(raw.split())
    if not text or len(text) > 180:
        return ""
    return text


def google_search_url(query: str) -> str:
    text = clean_query(query)
    if not text:
        return ""
    return "https://www.google.com/search?" + urlencode({"q": text})


def youtube_search_url(query: str) -> str:
    text = clean_query(query)
    if not text:
        return ""
    return "https://www.youtube.com/results?" + urlencode({"search_query": text})


def youtube_watch_url(video_id: str) -> str:
    if not _VIDEO_ID.fullmatch(video_id or ""):
        return ""
    return f"https://www.youtube.com/watch?v={video_id}"


def confirmed_media_url(kind: str, url: str) -> str:
    """Return the URL when it is one exact allowed destination."""
    if not isinstance(url, str) or not url or any(ord(ch) < 32 for ch in url):
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    host = (parts.hostname or "").lower().rstrip(".")
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
        or parts.fragment
        or host not in {"www.google.com", "www.youtube.com"}
    ):
        return ""
    query = parse_qsl(parts.query, keep_blank_values=True)
    names = [name for name, _value in query]
    if kind == "google-search" and host == "www.google.com" and parts.path == "/search" and names == ["q"] and query[0][1]:
        rebuilt = urlunsplit(("https", "www.google.com", "/search", urlencode(query), ""))
    elif kind == "youtube-search" and host == "www.youtube.com" and parts.path == "/results" and names == ["search_query"] and query[0][1]:
        rebuilt = urlunsplit(("https", "www.youtube.com", "/results", urlencode(query), ""))
    elif kind == "youtube-video" and host == "www.youtube.com" and parts.path == "/watch" and names == ["v"] and _VIDEO_ID.fullmatch(query[0][1]):
        rebuilt = f"https://www.youtube.com/watch?v={query[0][1]}"
    else:
        return ""
    return rebuilt if rebuilt == url else ""


def position_request(title: str) -> bool:
    text = " ".join((title or "").casefold().split())
    return bool(_POSITION.fullmatch(text))


def match_title(videos, title: str):
    """Return one video, 'ambiguous', or None. Position words never match."""
    if position_request(title):
        return None
    needle = " ".join((title or "").casefold().split())
    if len(needle) < 2:
        return None
    exact = [item for item in videos if " ".join(item["title"].casefold().split()) == needle]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        return "ambiguous"
    return None


def extract_videos(html: str, limit: int = 8):
    """Read video ids and titles from a YouTube results page. Page text stays untrusted."""
    found = []
    seen = set()
    for chunk in (html or "").split('"videoRenderer"')[1:]:
        window = chunk[:5000]
        identity = re.search(r'"videoId"\s*:\s*"([A-Za-z0-9_-]{11})"', window)
        title = re.search(r'"title"\s*:\s*\{"runs"\s*:\s*\[\{"text"\s*:\s*"((?:\\.|[^"\\])*)"', window)
        if not identity or not title:
            continue
        video_id = identity.group(1)
        if video_id in seen or not _VIDEO_ID.fullmatch(video_id):
            continue
        try:
            label = json.loads('"' + title.group(1) + '"')
        except json.JSONDecodeError:
            continue
        label = " ".join(str(label).split())
        if not label:
            continue
        seen.add(video_id)
        found.append({"id": video_id, "title": label})
        if len(found) >= limit:
            break
    return found


class _YouTubeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if confirmed_media_url("youtube-search", newurl):
            return urllib.request.Request(newurl, headers={"User-Agent": "JARVIS"})
        raise urllib.error.URLError("The YouTube results page redirected away from YouTube.")


def fetch_youtube_results(query: str, opener=None):
    url = confirmed_media_url("youtube-search", youtube_search_url(query))
    if not url:
        return []
    request = urllib.request.Request(url, headers={"User-Agent": "JARVIS", "Accept-Language": "*"})
    client = opener or urllib.request.build_opener(_YouTubeRedirect)
    try:
        with client.open(request, timeout=_TIMEOUT) as response:
            final = confirmed_media_url("youtube-search", response.geturl())
            if not final:
                return []
            chunks = []
            total = 0
            while total < _MAX_BYTES:
                block = response.read(min(65536, _MAX_BYTES - total))
                if not block:
                    break
                chunks.append(block)
                total += len(block)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []
    return extract_videos(b"".join(chunks).decode("utf-8", "replace"))


def retrieved_titles(videos) -> str:
    labels = [item["title"] for item in videos if item.get("title")]
    if not labels:
        return ""
    return "; ".join(labels)
