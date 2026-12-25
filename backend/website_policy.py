"""Website routing, grants, and read-only rules for Phase 14.3.

This module does not open Chrome, read cookies, or store credentials.
Webpage text is untrusted data.
"""

import re
from urllib.parse import quote_plus, urlsplit

from browser_policy import allowed_url, sanitize_untrusted, untrusted_note

WEBSITE_ACCESS_TOOL = {
    "name": "website_access",
    "description": (
        "Authorize, finish manual sign-in, inspect, or disconnect one website integration. "
        "Pass site as github, youtube, or linkedin. Pass action as authorize, login_complete, status, or disconnect. "
        "Authorize needs the owner's separate informed approval for that website. "
        "Login is completed manually by the owner. Do not read or type credentials. "
        "Disconnect revokes that website immediately."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "site": {"type": "STRING", "description": "github, youtube, or linkedin."},
            "action": {"type": "STRING", "description": "authorize, login_complete, status, or disconnect."},
        },
        "required": ["action"],
    },
}

GITHUB_REPO_TOOL = {
    "name": "github_repository",
    "description": (
        "Read a GitHub repository: open it, read the README, inspect a source file, list repository information, or summarize the project. "
        "Pass repository as owner/name. Pass action as open, readme, file, info, or summarize. "
        "For file, pass path. Public repositories use the public browser or the official GitHub API. "
        "Private or signed-in repositories need explicit GitHub authorization. "
        "Do not edit, commit, push, or delete anything."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "repository": {"type": "STRING", "description": "Repository as owner/name."},
            "action": {"type": "STRING", "description": "open, readme, file, info, or summarize."},
            "path": {"type": "STRING", "description": "Source file path, only for the file action."},
            "authorized": {"type": "BOOLEAN", "description": "True only when he asked to use the authorized GitHub session."},
        },
        "required": ["repository", "action"],
    },
}

YOUTUBE_LIBRARY_TOOL = {
    "name": "youtube_library",
    "description": (
        "Search YouTube tutorials and videos, open a channel, read public video metadata, or open a requested video "
        "in the isolated JARVIS browser. Pass action as search, channel, metadata, or open. "
        "Do not subscribe, comment, like, or purchase. Do not use the owner's personal Chrome profile."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "search, channel, metadata, or open."},
            "query": {"type": "STRING", "description": "Search words, channel name, or video title or address."},
            "authorized": {"type": "BOOLEAN", "description": "True only when he asked to use the authorized YouTube session."},
        },
        "required": ["action", "query"],
    },
}

LINKEDIN_JOBS_TOOL = {
    "name": "linkedin_jobs",
    "description": (
        "Find internships or job listings and extract eligibility, requirements, and application links. "
        "Prefer public employer career pages. Pass action as search or details. "
        "Pass query for a search, or url for one listing. "
        "Do not apply, send messages, or change a profile. Do not scrape restricted account data."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "search or details."},
            "query": {"type": "STRING", "description": "Internship or job search words."},
            "url": {"type": "STRING", "description": "One public listing or career-page address."},
            "authorized": {"type": "BOOLEAN", "description": "True only when he asked to use the authorized LinkedIn session."},
        },
        "required": ["action"],
    },
}

WEBSITE_TOOLS = frozenset({
    "website_access",
    "github_repository",
    "youtube_library",
    "linkedin_jobs",
})

SITES = ("github", "youtube", "linkedin")

SITE_HOSTS = {
    "github": ("github.com", "www.github.com", "api.github.com", "raw.githubusercontent.com"),
    "youtube": ("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"),
    "linkedin": ("linkedin.com", "www.linkedin.com"),
}

LOGIN_URLS = {
    "github": "https://github.com/login",
    "youtube": "https://accounts.google.com/ServiceLogin?service=youtube",
    "linkedin": "https://www.linkedin.com/login",
}

SITE_LABELS = {
    "github": "GitHub",
    "youtube": "YouTube",
    "linkedin": "LinkedIn",
}

_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_PATH = re.compile(r"^[A-Za-z0-9_./-]+$")
_VIDEO_ID = re.compile(r"(?:v=|/shorts/|youtu\.be/)([A-Za-z0-9_-]{11})")
_SECRET = re.compile(
    r"(password|passwd|token|cookie|authorization|bearer|sessionid|api[_-]?key|secret)\s*[:=]\s*\S+",
    re.I,
)
_PRIVATE_ACCOUNT = (
    "private message",
    "direct message",
    "inbox",
    "password",
    "two-factor",
    "recovery code",
    "access token",
    "session cookie",
)
_BLOCKED_GITHUB = ("/edit", "/settings", "/delete", "/commit", "/compare", "/pull/new", "/issues/new")
_BLOCKED_YOUTUBE = ("subscribe", "unsubscribe", "comment", "like this", "buy", "purchase", "join membership")
_BLOCKED_LINKEDIN = ("/messaging", "/feed", "/mynetwork", "/in/", "easy apply", "apply now", "send message")
_WRITE_WORDS = (
    "edit",
    "commit",
    "push",
    "delete",
    "fork",
    "star",
    "subscribe",
    "comment",
    "like",
    "purchase",
    "buy",
    "apply",
    "message",
    "connect",
    "follow",
)


def clean_site(value: str) -> str:
    site = str(value or "").strip().lower()
    return site if site in SITES else ""


def clean_repo(value: str) -> str:
    text = str(value or "").strip().strip("/")
    text = text.replace("https://github.com/", "").replace("http://github.com/", "")
    text = text.split("?")[0].split("#")[0].strip("/")
    parts = [part for part in text.split("/") if part]
    if len(parts) >= 2:
        text = f"{parts[0]}/{parts[1]}"
    if ".." in text or text.startswith(".") or "/" not in text:
        return ""
    return text if _REPO.match(text) else ""


def clean_path(value: str) -> str:
    text = str(value or "").strip().lstrip("/")
    if not text or ".." in text or not _PATH.match(text):
        return ""
    return text


def host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def site_for_url(url: str) -> str:
    host = host_of(url)
    for site, hosts in SITE_HOSTS.items():
        if host in hosts or any(host.endswith("." + item) for item in hosts):
            return site
    return ""


def allowed_site_url(site: str, url: str) -> str:
    checked = allowed_url(url)
    if not checked:
        return ""
    if site_for_url(checked) != site:
        return ""
    return checked


def cross_site_blocked(granted_site: str, url: str) -> bool:
    """An authorized session may stay only on the approved website."""
    site = site_for_url(url)
    return bool(site) and site != granted_site


def github_write_blocked(url: str) -> bool:
    path = (urlsplit(url).path or "").lower()
    return any(marker in path for marker in _BLOCKED_GITHUB)


def youtube_write_blocked(text: str) -> bool:
    label = " ".join(str(text or "").lower().split())
    return any(word in label for word in _BLOCKED_YOUTUBE)


def linkedin_restricted(url: str, text: str = "") -> bool:
    path = (urlsplit(url).path or "").lower()
    blob = f"{path} {text}".lower()
    return any(marker in blob for marker in _BLOCKED_LINKEDIN)


def read_only_blocked(action: str) -> bool:
    label = " ".join(str(action or "").lower().split())
    return any(word == label or label.startswith(word + " ") for word in _WRITE_WORDS)


def redact_sensitive(text: str, limit: int = 1800) -> str:
    cleaned = sanitize_untrusted(text, limit)
    cleaned = _SECRET.sub(r"\1=[redacted]", cleaned)
    for marker in _PRIVATE_ACCOUNT:
        if marker in cleaned.lower():
            cleaned = re.sub(re.escape(marker), "[private]", cleaned, flags=re.I)
    return cleaned


def looks_like_login_wall(text: str, url: str = "") -> bool:
    path = ""
    try:
        path = (urlsplit(url).path or "").lower()
    except ValueError:
        path = ""
    if any(marker in path for marker in ("/login", "/signin", "/checkpoint", "/authwall")):
        return True
    blob = f"{url} {text}".lower()
    markers = (
        "sign in to continue",
        "log in to continue",
        "join linkedin",
        "authwall",
        "to continue to youtube",
    )
    return any(marker in blob for marker in markers)


def still_on_login(site: str, url: str, title: str = "") -> bool:
    """True when the authorized browser is still on a sign-in page. Does not read credentials."""
    host = host_of(url)
    path = ""
    try:
        path = (urlsplit(url).path or "").lower()
    except ValueError:
        path = ""
    label = str(title or "").lower()
    if site == "youtube" and "accounts.google.com" in host:
        return True
    if any(marker in path for marker in ("/login", "/signin", "/uas/login", "/checkpoint", "/authwall")):
        return True
    return "sign in" in label or "log in" in label or label.startswith("login")


def looks_like_captcha(text: str) -> bool:
    blob = str(text or "").lower()
    return any(marker in blob for marker in ("unusual traffic", "verify you are human", "complete the captcha"))


def youtube_search_url(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def youtube_channel_url(query: str) -> str:
    text = str(query or "").strip()
    if text.startswith("http"):
        return allowed_site_url("youtube", text)
    handle = text[1:] if text.startswith("@") else text
    handle = re.sub(r"[^A-Za-z0-9._-]", "", handle)
    if not handle:
        return ""
    return f"https://www.youtube.com/c/{handle}"


def youtube_watch_url(query: str) -> str:
    text = str(query or "").strip()
    if text.startswith("http"):
        checked = allowed_site_url("youtube", text)
        if checked and _VIDEO_ID.search(checked):
            return checked
        return ""
    match = _VIDEO_ID.search(text)
    if match:
        return f"https://www.youtube.com/watch?v={match.group(1)}"
    return ""


def linkedin_jobs_url(query: str) -> str:
    return "https://www.linkedin.com/jobs/search/?keywords=" + quote_plus(query)


def github_repo_url(repo: str) -> str:
    return f"https://github.com/{repo}"


def github_file_url(repo: str, path: str) -> str:
    return f"https://github.com/{repo}/blob/HEAD/{path}"


def spoken_website(code: str, detail: str = "") -> str:
    detail = redact_sensitive(detail, 500)
    messages = {
        "unauthorized": "Computer control is off. Ask him to allow it. Do not open a website session.",
        "denied": "That website authorization was denied. Nothing was opened.",
        "unknown-site": "Ask which website: GitHub, YouTube, or LinkedIn. Do not invent one.",
        "needs-approval": "That website needs his separate informed approval. Ask for it. Do not open an authorized session.",
        "login-pending": "Sign-in is in progress. Do not read the page, type, or inspect credentials. Wait until he finishes signing in.",
        "needs-login": "That page needs a signed-in session. Ask him to authorize the website and sign in himself. Do not type a password.",
        "revoked": "Website access was disconnected. Say that. Do not continue.",
        "read-only": "That action would change the website. JARVIS is read-only. Nothing was changed.",
        "cross-site": "That address belongs to another website. The authorized session stays on the approved site.",
        "sensitive": "That field or account detail is private. Do not read or speak it.",
        "captcha": "The website presented a CAPTCHA or access challenge. Do not solve or bypass it.",
        "rate-limit": "The website rate limit was reached. Stop and say that. Do not retry around it.",
        "failed": "The website action failed. Say that. Do not claim success.",
        "unverified": "The website result could not be verified. Say that. Do not claim success.",
        "empty": "Ask for a clearer repository, video, or job search. Do not invent one.",
        "public-default": "Public research stays the default. Use the isolated public browser unless he asked for an authorized website.",
    }
    base = messages.get(code, messages["failed"])
    if detail and code in {"ok", "read"}:
        return detail
    if detail:
        return f"{base} {detail}"
    return base


def public_mode_note(mode: str, site: str = "") -> str:
    if mode == "authorized" and site:
        return f"Authorized browser is active for {SITE_LABELS.get(site, site)}. Operations stay read-only."
    return "Public browser is active. Research and browsing stay in the isolated public session."


def format_untrusted(title: str, url: str, text: str, extra: str = "") -> str:
    parts = [
        untrusted_note(),
        f"Title: {redact_sensitive(title, 160) or 'untitled'}.",
        f"Address: {url or 'unknown'}.",
    ]
    body = redact_sensitive(text)
    if body:
        parts.append("Visible text: " + body)
    if extra:
        parts.append(redact_sensitive(extra, 800))
    return " ".join(parts)
