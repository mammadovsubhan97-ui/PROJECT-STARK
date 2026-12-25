"""Public and authorized website sessions.

The public session is the existing isolated Chrome profile.
The authorized session uses a separate sandboxed profile. It does not attach
to the owner's Chrome profile, copy passwords, or copy cookies.
"""

import asyncio
import json
import urllib.error
import urllib.request
from urllib.parse import quote

from browser_driver import authorized_profile_dir, isolated_profile_dir
from browser_policy import allowed_url, sanitize_untrusted
from browser_session import BrowserSession
from research_policy import unwrap_result_url
from website_policy import (
    LOGIN_URLS,
    SITE_LABELS,
    SITES,
    allowed_site_url,
    clean_path,
    clean_repo,
    clean_site,
    cross_site_blocked,
    format_untrusted,
    github_file_url,
    github_repo_url,
    github_write_blocked,
    linkedin_jobs_url,
    linkedin_restricted,
    looks_like_captcha,
    looks_like_login_wall,
    still_on_login,
    public_mode_note,
    read_only_blocked,
    redact_sensitive,
    site_for_url,
    spoken_website,
    youtube_channel_url,
    youtube_search_url,
    youtube_watch_url,
    youtube_write_blocked,
)

GITHUB_API = "https://api.github.com"
_API_LIMIT = 200000


def default_github_fetch(path: str, raw: bool = False) -> dict:
    """Read the official public GitHub API. Never send a token or cookie."""
    url = GITHUB_API + path
    headers = {
        "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
        "User-Agent": "PROJECT-STARK-JARVIS",
    }
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            body = response.read(_API_LIMIT)
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        if exc.code in {403, 429}:
            remaining = ""
            try:
                remaining = exc.headers.get("X-RateLimit-Remaining") or ""
            except Exception:
                remaining = ""
            if remaining == "0" or exc.code == 429:
                return {"code": "rate-limit", "status": exc.code}
            return {"code": "http", "status": exc.code}
        if exc.code == 404:
            return {"code": "missing", "status": 404}
        return {"code": "http", "status": exc.code}
    except Exception:
        return {"code": "failed"}
    if raw:
        text = body.decode("utf-8", errors="replace")
        return {"code": "ok", "status": status, "text": text, "url": url}
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return {"code": "failed"}
    return {"code": "ok", "status": status, "data": data, "url": url}


class WebsiteSession:
    def __init__(self, public_session, authorized_session=None, github_fetch=None):
        self.public = public_session
        self.authorized = authorized_session
        self.github_fetch = github_fetch or default_github_fetch
        self.grants = set()
        self.login_pending = ""
        self.active_site = ""
        self.mode = "public"

    def public_state(self) -> dict:
        return {
            "mode": self.mode,
            "site": self.active_site,
            "grants": sorted(self.grants),
            "login_pending": self.login_pending,
            "public_profile": str(isolated_profile_dir()),
            "authorized_profile": str(authorized_profile_dir()),
        }

    def inspection_suspended(self) -> bool:
        return bool(self.login_pending)

    async def close(self):
        self.grants.clear()
        self.login_pending = ""
        self.active_site = ""
        self.mode = "public"
        if self.authorized is not None:
            await self.authorized.close()

    async def disconnect(self, site: str = "") -> str:
        wanted = clean_site(site) if site else ""
        if site and not wanted:
            return spoken_website("unknown-site")
        if wanted:
            self.grants.discard(wanted)
            if self.login_pending == wanted:
                self.login_pending = ""
            if self.active_site == wanted:
                self.active_site = ""
                self.mode = "public"
        else:
            self.grants.clear()
            self.login_pending = ""
            self.active_site = ""
            self.mode = "public"
        if not self.grants and self.authorized is not None:
            await self.authorized.close()
        if wanted:
            return f"{SITE_LABELS[wanted]} access is disconnected. Public browsing remains available."
        return "All authorized websites are disconnected. Public browsing remains available."

    async def access(self, action: str, site: str = "", approved: bool = False) -> str:
        action = str(action or "").strip().lower()
        if action == "status":
            return self._status_text()
        if action == "disconnect":
            return await self.disconnect(site)
        wanted = clean_site(site)
        if not wanted:
            return spoken_website("unknown-site")
        if action == "authorize":
            if not approved:
                return spoken_website("needs-approval")
            return await self._begin_login(wanted)
        if action == "login_complete":
            if not approved:
                return spoken_website("needs-approval")
            return await self._finish_login(wanted)
        return spoken_website("empty")

    async def github(self, repository: str, action: str, path: str = "", authorized: bool = False) -> str:
        if self.inspection_suspended():
            return spoken_website("login-pending")
        if read_only_blocked(action):
            return spoken_website("read-only")
        repo = clean_repo(repository)
        action = str(action or "").strip().lower()
        if not repo or action not in {"open", "readme", "file", "info", "summarize"}:
            return spoken_website("empty")
        if authorized:
            return await self._github_authorized(repo, action, path)
        return await self._github_public(repo, action, path)

    async def youtube(self, action: str, query: str, authorized: bool = False) -> str:
        if self.inspection_suspended():
            return spoken_website("login-pending")
        if read_only_blocked(action) or youtube_write_blocked(action) or youtube_write_blocked(query):
            return spoken_website("read-only")
        action = str(action or "").strip().lower()
        query = " ".join(str(query or "").split())
        if not query or action not in {"search", "channel", "metadata", "open"}:
            return spoken_website("empty")
        session, blocked = self._session_for("youtube", authorized)
        if blocked:
            return blocked
        if action == "search":
            return await self._open_and_read(session, youtube_search_url(query), "youtube", expect="youtube.com")
        if action == "channel":
            url = youtube_channel_url(query)
            if not url:
                return spoken_website("empty")
            return await self._open_and_read(session, url, "youtube", expect="youtube.com")
        watch = youtube_watch_url(query)
        if not watch:
            search = await self._open_and_read(session, youtube_search_url(query), "youtube", expect="youtube.com")
            if "could not be verified" in search or "failed" in search.lower() or "CAPTCHA" in search:
                return search
            page = await session.driver.links()
            if page.get("code") != "ok":
                page = await session.driver.read()
            watch = self._first_watch_url(page)
            if not watch:
                return spoken_website("unverified", "No public video address was retrieved.")
        opened = await self._open_and_read(session, watch, "youtube", expect="watch")
        if action == "open" and "could not be verified" not in opened and "failed" not in opened.lower():
            return opened + " The video page is open. Playback was not claimed."
        return opened

    async def linkedin(self, action: str, query: str = "", url: str = "", authorized: bool = False) -> str:
        if self.inspection_suspended():
            return spoken_website("login-pending")
        if read_only_blocked(action) or linkedin_restricted(url, query):
            return spoken_website("read-only")
        action = str(action or "").strip().lower()
        query = " ".join(str(query or "").split())
        if action not in {"search", "details"}:
            return spoken_website("empty")
        if action == "search" and not query:
            return spoken_website("empty")
        if action == "details" and not (url or query):
            return spoken_website("empty")
        if action == "search" and not authorized:
            career = await self._career_search(query)
            if career:
                return career
        session, blocked = self._session_for("linkedin", authorized)
        if blocked and not authorized:
            public = await self._open_and_read(self.public, linkedin_jobs_url(query or url), "linkedin", expect="linkedin.com")
            if "needs a signed-in session" in public or "CAPTCHA" in public:
                return public + " Public employer career pages are preferred when LinkedIn requires sign-in."
            return public
        if blocked:
            return blocked
        target = allowed_url(url) if url else linkedin_jobs_url(query)
        if url and (not target or site_for_url(target) not in {"", "linkedin"}):
            if target and site_for_url(target) != "linkedin":
                return await self._open_and_read(self.public, target, "", expect="")
            return spoken_website("empty")
        if linkedin_restricted(target):
            return spoken_website("read-only")
        return await self._open_and_read(session, target, "linkedin", expect="")

    def _status_text(self) -> str:
        grants = ", ".join(SITE_LABELS[site] for site in sorted(self.grants)) or "none"
        pending = SITE_LABELS.get(self.login_pending, "none")
        return (
            f"{public_mode_note(self.mode, self.active_site)} "
            f"Authorized websites: {grants}. Sign-in pending: {pending}."
        )

    async def _begin_login(self, site: str) -> str:
        if self.authorized is None:
            return spoken_website("failed")
        self.login_pending = site
        self.mode = "authorized"
        self.active_site = site
        url = LOGIN_URLS[site]
        result = await self.authorized.navigate(url)
        if "not allowed" in result or "failed" in result.lower() or "timed out" in result:
            self.login_pending = ""
            self.mode = "public"
            self.active_site = ""
            return spoken_website("failed", "The sign-in page did not open.")
        return (
            f"{SITE_LABELS[site]} authorization is approved. "
            "The authorized browser is open for manual sign-in. "
            "JARVIS will not read or type credentials. "
            "Say when sign-in is finished, or use login complete. "
            "Public research stays the default for other requests."
        )

    async def _finish_login(self, site: str) -> str:
        if self.login_pending != site:
            return spoken_website("failed", "No sign-in is waiting for that website.")
        if self.authorized is None:
            return spoken_website("failed")
        page = await self.authorized.driver.current()
        url = str(page.get("url") or "")
        title = str(page.get("title") or "")
        if page.get("code") != "ok":
            return spoken_website("unverified", "The authorized browser is not on that website.")
        if still_on_login(site, url, title):
            return spoken_website("unverified", "Sign-in is not finished. Complete sign-in yourself, then leave the login page.")
        if site_for_url(url) != site:
            return spoken_website("unverified", "The authorized browser is not on that website.")
        self.login_pending = ""
        self.grants.add(site)
        self.mode = "authorized"
        self.active_site = site
        return (
            f"{SITE_LABELS[site]} is authorized for read-only use. "
            "Credentials were not read. Disconnect at any time to revoke access."
        )

    def _session_for(self, site: str, authorized: bool):
        if not authorized:
            self.mode = "public"
            self.active_site = ""
            return self.public, ""
        if site not in self.grants:
            return None, spoken_website("needs-approval")
        if self.authorized is None:
            return None, spoken_website("failed")
        self.mode = "authorized"
        self.active_site = site
        return self.authorized, ""

    async def _github_public(self, repo: str, action: str, path: str) -> str:
        self.mode = "public"
        self.active_site = ""
        if action == "open":
            return await self._open_and_read(self.public, github_repo_url(repo), "github", expect=repo.split("/")[1])
        info = self.github_fetch(f"/repos/{repo}")
        if info.get("code") == "rate-limit":
            return spoken_website("rate-limit")
        if info.get("code") == "missing":
            return spoken_website("needs-login", "The public GitHub API did not return that repository.")
        if info.get("code") != "ok" or not isinstance(info.get("data"), dict):
            opened = await self._open_and_read(self.public, github_repo_url(repo), "github", expect="")
            return opened
        data = info["data"]
        summary = self._github_info_text(repo, data)
        if action == "info":
            return summary
        if action == "readme":
            readme = self.github_fetch(f"/repos/{repo}/readme", raw=True)
            if readme.get("code") == "rate-limit":
                return spoken_website("rate-limit")
            if readme.get("code") != "ok":
                return spoken_website("failed", "The README was not retrieved.")
            text = redact_sensitive(readme.get("text") or "")
            if not text:
                return spoken_website("unverified", "The README was empty.")
            return format_untrusted(f"{repo} README", f"https://github.com/{repo}", text)
        if action == "file":
            cleaned = clean_path(path)
            if not cleaned:
                return spoken_website("empty")
            payload = self.github_fetch(f"/repos/{repo}/contents/{quote(cleaned)}")
            if payload.get("code") == "rate-limit":
                return spoken_website("rate-limit")
            if payload.get("code") != "ok":
                return spoken_website("failed", "That source file was not retrieved.")
            text = self._github_file_text(payload.get("data"))
            if not text:
                return spoken_website("unverified", "That source file had no readable text.")
            return format_untrusted(f"{repo}/{cleaned}", github_file_url(repo, cleaned), text)
        readme = self.github_fetch(f"/repos/{repo}/readme", raw=True)
        readme_text = redact_sensitive((readme.get("text") or "")[:800]) if readme.get("code") == "ok" else "README unavailable."
        return summary + " README excerpt: " + readme_text

    async def _github_authorized(self, repo: str, action: str, path: str) -> str:
        session, blocked = self._session_for("github", True)
        if blocked:
            return blocked
        if action == "file":
            cleaned = clean_path(path)
            if not cleaned:
                return spoken_website("empty")
            url = github_file_url(repo, cleaned)
        else:
            url = github_repo_url(repo)
        if github_write_blocked(url) or cross_site_blocked("github", url):
            return spoken_website("read-only" if github_write_blocked(url) else "cross-site")
        opened = await self._open_and_read(session, url, "github", expect=repo.split("/")[1])
        if action == "summarize" and "untrusted" in opened:
            return opened + " This summary uses only the retrieved repository page."
        return opened

    def _github_info_text(self, repo: str, data: dict) -> str:
        name = sanitize_untrusted(str(data.get("full_name") or repo), 80)
        description = redact_sensitive(str(data.get("description") or "No description."), 240)
        language = sanitize_untrusted(str(data.get("language") or "unknown"), 40)
        stars = data.get("stargazers_count")
        private = bool(data.get("private"))
        html = allowed_url(str(data.get("html_url") or github_repo_url(repo))) or github_repo_url(repo)
        visibility = "private" if private else "public"
        return (
            f"{public_mode_note(self.mode, self.active_site)} "
            f"Repository {name} is {visibility}. Language: {language}. "
            f"Stars: {stars if isinstance(stars, int) else 'unavailable'}. "
            f"Description: {description} Address: {html}."
        )

    def _github_file_text(self, data) -> str:
        if isinstance(data, dict) and data.get("encoding") == "base64" and data.get("content"):
            import base64
            try:
                raw = base64.b64decode(str(data.get("content") or ""), validate=False)
            except Exception:
                return ""
            return redact_sensitive(raw.decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            return redact_sensitive(str(data.get("content") or ""))
        return ""

    async def _career_search(self, query: str) -> str:
        search = "https://www.bing.com/search?q=" + quote(f"{query} careers internship official")
        opened = await self.public.navigate(search)
        if "not allowed" in opened or "failed" in opened.lower() or "timed out" in opened:
            return ""
        page = await self.public.driver.read()
        if page.get("code") != "ok":
            return ""
        if not (page.get("title") and page.get("text")):
            await asyncio.sleep(2)
            page = await self.public.driver.read()
            if page.get("code") != "ok":
                return ""
        text = str(page.get("text") or "")
        if looks_like_captcha(text):
            return spoken_website("captcha")
        candidates = await self._career_candidates()
        if not candidates:
            await asyncio.sleep(2)
            candidates = await self._career_candidates()
        for href, _label in candidates:
            detail = await self._open_and_read(self.public, href, "", expect="")
            if "untrusted" in detail and "bing.com" not in detail:
                return (
                    "Public employer career page. "
                    + detail
                    + " Eligibility, requirements, and application links are taken only from this retrieved page."
                )
        return ""

    async def _career_candidates(self):
        page = await self.public.driver.read()
        listed = page if page.get("code") == "ok" else {"links": []}
        getter = getattr(self.public.driver, "links", None)
        if getter:
            linked = await getter()
            if isinstance(linked, dict) and linked.get("code") == "ok":
                listed = linked
        found = []
        for item in listed.get("links") or []:
            raw = item.get("href") or ""
            href = unwrap_result_url(raw) or allowed_url(raw)
            label = str(item.get("name") or "").lower()
            if not href:
                continue
            host = href.lower()
            if any(marker in host for marker in ("linkedin.com", "bing.com", "google.com", "duckduckgo.com", "wikipedia.org")):
                continue
            destination = host.split("?", 1)[0]
            if any(word in label or word in destination for word in ("career", "jobs", "intern", "greenhouse", "lever.co", "workday")):
                found.append((href, label))
        return found

    async def _open_and_read(self, session, url: str, site: str, expect: str = "") -> str:
        checked = allowed_url(url)
        if not checked:
            return spoken_website("failed", "That destination is not allowed.")
        if site and site_for_url(checked) not in {site, ""} and not (site == "youtube" and "google.com" in checked):
            if session is self.authorized:
                return spoken_website("cross-site")
        if session is self.authorized and self.active_site and cross_site_blocked(self.active_site, checked):
            return spoken_website("cross-site")
        if github_write_blocked(checked) or linkedin_restricted(checked):
            return spoken_website("read-only")
        opened = await session.navigate(checked)
        if "failed" in opened.lower() or "timed out" in opened.lower():
            await asyncio.sleep(2)
            opened = await session.navigate(checked)
        page = await session.driver.read()
        if page.get("code") != "ok" or not (page.get("title") and page.get("text")):
            await asyncio.sleep(2)
            page = await session.driver.read()
        if page.get("code") != "ok":
            return spoken_website("failed", opened)
        current = str(page.get("url") or "")
        title = str(page.get("title") or "")
        text = str(page.get("text") or "")
        if not title and not text:
            return spoken_website("unverified", "The page opened, but no readable content was retrieved.")
        if looks_like_captcha(text) or looks_like_captcha(title):
            return spoken_website("captcha")
        if looks_like_login_wall(text, current) and site in SITES and site not in self.grants:
            return spoken_website("needs-login")
        if expect and expect.lower() not in f"{current} {title}".lower():
            return spoken_website("unverified")
        if "timed out" in opened or "failed" in opened.lower() or "not allowed" in opened:
            return spoken_website("failed", opened)
        extra = public_mode_note(self.mode, self.active_site)
        listed = page
        getter = getattr(session.driver, "links", None)
        if getter:
            linked = await getter()
            if isinstance(linked, dict) and linked.get("code") == "ok":
                listed = linked
        links = []
        for item in (listed.get("links") or [])[:8]:
            href = allowed_url(item.get("href") or "")
            name = redact_sensitive(item.get("name") or "", 80)
            if name or href:
                links.append(f"{name} ({href})" if href else name)
        if links:
            extra += " Links: " + "; ".join(links) + "."
        return format_untrusted(title, current or checked, text, extra)

    def _first_watch_url(self, page: dict) -> str:
        for item in page.get("links") or []:
            watch = youtube_watch_url(item.get("href") or "")
            if watch:
                return watch
        return ""
