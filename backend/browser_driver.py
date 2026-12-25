"""Drive an isolated Google Chrome session through Playwright.

The session uses a dedicated profile directory. It does not open the owner's
Chrome profile, cookies, or stored passwords.
"""

import os
import subprocess
from pathlib import Path

from browser_policy import allowed_url, classify_target

CHROME_PATH = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
NAV_TIMEOUT_MS = 15000
ACTION_TIMEOUT_MS = 8000

_INSPECT_SCRIPT = """
() => {
  const nodes = Array.from(document.querySelectorAll(
    'a, button, input, textarea, select, [role="button"], [role="link"], [role="textbox"], [role="searchbox"]'
  ));
  const visible = [];
  for (const node of nodes) {
    const style = window.getComputedStyle(node);
    const box = node.getBoundingClientRect();
    if (style.visibility === 'hidden' || style.display === 'none' || box.width < 2 || box.height < 2) {
      continue;
    }
    const tag = (node.tagName || '').toLowerCase();
    const role = node.getAttribute('role') || tag;
    const name = (node.getAttribute('aria-label') || node.innerText || node.value || node.getAttribute('placeholder') || node.getAttribute('name') || '').trim();
    visible.push({
      id: String(visible.length + 1),
      role,
      name: name.slice(0, 80),
      tag,
      input_type: (node.getAttribute('type') || '').toLowerCase(),
      href: node.href || '',
    });
    if (visible.length >= 40) {
      break;
    }
  }
  return visible;
}
"""

_LINKS_SCRIPT = """
() => {
  const nodes = Array.from(document.querySelectorAll('li.b_algo h2 a, a[href]'));
  const links = [];
  const seen = new Set();
  for (const node of nodes) {
    const href = node.href || '';
    const name = (node.innerText || node.getAttribute('aria-label') || '').trim().slice(0, 80);
    if (!href || seen.has(href)) {
      continue;
    }
    seen.add(href);
    links.push({ name, href });
    if (links.length >= 40) {
      break;
    }
  }
  return links;
}
"""

_READ_SCRIPT = """
() => {
  const headings = Array.from(document.querySelectorAll('h1, h2, h3')).slice(0, 12).map((node) => (node.innerText || '').trim()).filter(Boolean);
  const links = Array.from(document.querySelectorAll('a[href]')).slice(0, 20).map((node) => ({
    name: (node.innerText || node.getAttribute('aria-label') || '').trim().slice(0, 80),
    href: node.href || '',
  })).filter((item) => item.name || item.href);
  const time = document.querySelector('time[datetime]');
  const meta = document.querySelector('meta[property="article:published_time"], meta[name="date"], meta[name="pubdate"], meta[name="publish-date"]');
  const published = (time && (time.getAttribute('datetime') || time.innerText)) || (meta && meta.getAttribute('content')) || '';
  const text = (document.body && document.body.innerText) ? document.body.innerText : '';
  return { title: document.title || '', headings, links, published: String(published).slice(0, 40), text: text.slice(0, 16000) };
}
"""


def isolated_profile_dir() -> Path:
    return Path.home() / "Library" / "Caches" / "PROJECT-STARK" / "chrome-isolated"


def authorized_profile_dir() -> Path:
    return Path.home() / "Library" / "Caches" / "PROJECT-STARK" / "chrome-authorized"


def chrome_available() -> bool:
    return os.path.isfile(CHROME_PATH)


def chrome_launch_options(headless: bool = False) -> dict:
    """Playwright Chrome launch settings. The sandbox stays on."""
    return {
        "channel": "chrome",
        "headless": bool(headless),
        "accept_downloads": False,
        "chromium_sandbox": True,
        "viewport": {"width": 1280, "height": 800},
        "args": ["--disable-extensions", "--no-first-run", "--no-default-browser-check"],
    }


def isolated_chrome_command(profile_dir=None) -> str:
    """Return the isolated Chrome browser command line, or an empty string."""
    profile = str(profile_dir or isolated_profile_dir())
    try:
        output = subprocess.check_output(["ps", "-ax", "-o", "command="], text=True)
    except Exception:
        return ""
    for line in output.splitlines():
        if (
            "Google Chrome.app/Contents/MacOS/Google Chrome" in line
            and profile in line
            and "--type=" not in line
        ):
            return line
    return ""


class PlaywrightChromeDriver:
    def __init__(self, headless: bool = False, profile_dir: str = ""):
        self.headless = headless
        self.profile_dir = Path(profile_dir) if profile_dir else isolated_profile_dir()
        self._playwright = None
        self._context = None
        self._page = None
        self._ids = {}

    async def close(self):
        context = self._context
        playwright = self._playwright
        self._page = None
        self._context = None
        self._playwright = None
        self._ids = {}
        try:
            if context is not None:
                await context.close()
        except Exception:
            pass
        finally:
            if playwright is not None:
                try:
                    await playwright.stop()
                except Exception:
                    pass

    async def navigate(self, url: str) -> dict:
        page = await self._ready()
        if isinstance(page, dict):
            return page
        return await self._goto(page, url)

    async def list_tabs(self) -> dict:
        ready = await self._ready(create=False)
        if isinstance(ready, dict):
            if ready.get("code") == "no-session":
                return {"code": "ok", "tabs": []}
            return ready
        tabs = []
        for index, page in enumerate(self._pages(), start=1):
            tab_id = self._id_for(page)
            tabs.append({
                "id": tab_id,
                "title": await self._title(page),
                "url": page.url,
                "current": page == self._page,
            })
        return {"code": "ok", "tabs": tabs}

    async def open_tab(self, url: str) -> dict:
        ready = await self._ready()
        if isinstance(ready, dict):
            return ready
        page = await self._context.new_page()
        self._page = page
        self._id_for(page)
        return await self._goto(page, url)

    async def switch_tab(self, tab_id: str) -> dict:
        page = self._page_for(tab_id)
        if page is None:
            return {"code": "missing-tab"}
        self._page = page
        await page.bring_to_front()
        return await self.current()

    async def close_tab(self, tab_id: str) -> dict:
        page = self._page_for(tab_id)
        if page is None:
            return {"code": "missing-tab"}
        await page.close()
        self._ids.pop(id(page), None)
        remaining = self._pages()
        self._page = remaining[-1] if remaining else None
        if self._page is None:
            return {"code": "ok", "url": "", "title": "", "tab": ""}
        return await self.current()

    async def history(self, action: str) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        try:
            if action == "back":
                await page.go_back(timeout=NAV_TIMEOUT_MS, wait_until="domcontentloaded")
            elif action == "forward":
                await page.go_forward(timeout=NAV_TIMEOUT_MS, wait_until="domcontentloaded")
            else:
                await page.reload(timeout=NAV_TIMEOUT_MS, wait_until="domcontentloaded")
        except Exception as exc:
            return self._error(exc)
        return await self._confirm(page)

    async def current(self) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        return await self._confirm(page)

    async def read(self, full: bool = False) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        confirmed = await self._confirm(page)
        if confirmed.get("code") != "ok":
            return confirmed
        try:
            data = await page.evaluate(_READ_SCRIPT)
        except Exception as exc:
            return self._error(exc)
        text = data.get("text") or ""
        if not full:
            text = text[:4000]
        confirmed.update({
            "headings": data.get("headings") or [],
            "text": text,
            "links": data.get("links") or [],
            "title": data.get("title") or confirmed.get("title") or "",
            "published": data.get("published") or "",
        })
        return confirmed

    async def links(self) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        confirmed = await self._confirm(page)
        if confirmed.get("code") != "ok":
            return confirmed
        try:
            links = await page.evaluate(_LINKS_SCRIPT)
            text = await page.evaluate("() => (document.body && document.body.innerText) ? document.body.innerText.slice(0, 4000) : ''")
        except Exception as exc:
            return self._error(exc)
        confirmed["links"] = links or []
        confirmed["text"] = text or ""
        confirmed["title"] = confirmed.get("title") or await self._title(page)
        return confirmed

    async def inspect(self) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        confirmed = await self._confirm(page)
        if confirmed.get("code") != "ok":
            return confirmed
        try:
            targets = await page.evaluate(_INSPECT_SCRIPT)
        except Exception as exc:
            return self._error(exc)
        snapshot = None
        accessibility = getattr(page, "accessibility", None)
        if accessibility is not None:
            try:
                snapshot = await accessibility.snapshot()
            except Exception:
                snapshot = None
        named = self._accessibility_names(snapshot)
        cleaned = []
        for item in targets or []:
            name = item.get("name") or named.get(item.get("role") or "", "")
            cleaned.append({
                "id": str(item.get("id")),
                "role": item.get("role") or item.get("tag") or "",
                "name": name,
                "tag": item.get("tag") or "",
                "input_type": item.get("input_type") or "",
                "href": item.get("href") or "",
            })
        confirmed["targets"] = cleaned
        self._live_targets = cleaned
        return confirmed

    async def find_target(self, target_id: str) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        inspected = await self.inspect()
        if inspected.get("code") != "ok":
            return inspected
        for item in inspected.get("targets") or []:
            if str(item.get("id")) == str(target_id):
                kind = classify_target(item.get("role"), item.get("name"), item.get("input_type"), item.get("tag"))
                return {
                    "code": "ok",
                    "target": {
                        "id": str(item.get("id")),
                        "role": item.get("role") or "",
                        "name": item.get("name") or "",
                        "kind": kind,
                    },
                }
        return {"code": "missing-target"}

    async def click_target(self, target_id: str) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        handle = await self._handle(page, target_id)
        if handle is None:
            return {"code": "missing-target"}
        try:
            await handle.click(timeout=ACTION_TIMEOUT_MS)
            await page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT_MS)
        except Exception as exc:
            return self._error(exc)
        return await self._confirm(page)

    async def type_target(self, target_id: str, text: str) -> dict:
        page = await self._ready(create=False)
        if isinstance(page, dict):
            return page
        handle = await self._handle(page, target_id)
        if handle is None:
            return {"code": "missing-target"}
        try:
            input_type = (await handle.get_attribute("type") or "").lower()
            if input_type == "password":
                return {"code": "password"}
            await handle.fill(text, timeout=ACTION_TIMEOUT_MS)
            value = await handle.input_value()
        except Exception as exc:
            return self._error(exc)
        return {"code": "ok", "value": value}

    async def load_html(self, html: str, url: str = "https://example.com/") -> dict:
        """Load local HTML for isolated tests. Production navigation does not use this."""
        page = await self._ready()
        if isinstance(page, dict):
            return page
        await page.set_content(html, wait_until="domcontentloaded")
        self._page = page
        return {
            "code": "ok",
            "url": url,
            "title": await self._title(page),
            "tab": self._id_for(page),
        }

    async def _ready(self, create: bool = True):
        if self._page is not None and not self._page.is_closed():
            return self._page
        pages = self._pages()
        if pages:
            self._page = pages[-1]
            return self._page
        if not create:
            return {"code": "no-session"}
        if self._context is not None:
            try:
                self._page = await self._context.new_page()
                self._id_for(self._page)
                return self._page
            except Exception:
                await self.close()
        started = await self._start()
        if started.get("code") != "ok":
            return started
        return self._page

    async def _start(self) -> dict:
        if self._context is not None or self._playwright is not None:
            await self.close()
        if not chrome_available():
            return {"code": "chrome-missing"}
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return {"code": "failed"}
        try:
            self.profile_dir.mkdir(parents=True, exist_ok=True)
            self._playwright = await async_playwright().start()
            options = chrome_launch_options(self.headless)
            if options.get("chromium_sandbox") is not True:
                await self.close()
                return {"code": "failed"}
            if any(str(arg).startswith("--no-sandbox") for arg in options.get("args") or []):
                await self.close()
                return {"code": "failed"}
            self._context = await self._playwright.chromium.launch_persistent_context(
                str(self.profile_dir),
                **options,
            )
            command = isolated_chrome_command(self.profile_dir)
            if not command or "--no-sandbox" in command:
                await self.close()
                return {"code": "failed"}
            self._context.set_default_timeout(ACTION_TIMEOUT_MS)
            self._context.on("page", self._on_page)
            self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
            self._id_for(self._page)
            return {"code": "ok"}
        except Exception:
            await self.close()
            return {"code": "failed"}

    def _on_page(self, page):
        self._id_for(page)
        page.on("download", lambda download: download.cancel())

    async def _goto(self, page, url: str) -> dict:
        safe = allowed_url(url)
        if not safe:
            return {"code": "rejected"}
        try:
            await page.goto(safe, timeout=NAV_TIMEOUT_MS, wait_until="domcontentloaded")
        except Exception as exc:
            return self._error(exc)
        return await self._confirm(page)

    async def _confirm(self, page) -> dict:
        if page is None or page.is_closed():
            return {"code": "closed"}
        url = page.url or ""
        if url.startswith("about:"):
            return {"code": "unverified", "url": url, "title": await self._title(page), "tab": self._id_for(page)}
        safe = allowed_url(url)
        if not safe:
            return {"code": "rejected"}
        return {
            "code": "ok",
            "url": safe,
            "title": await self._title(page),
            "tab": self._id_for(page),
        }

    async def _handle(self, page, target_id: str):
        targets = getattr(self, "_live_targets", None)
        if not targets:
            inspected = await self.inspect()
            targets = inspected.get("targets") or []
        match = next((item for item in targets if str(item.get("id")) == str(target_id)), None)
        if match is None:
            return None
        selector = "a, button, input, textarea, select, [role='button'], [role='link'], [role='textbox'], [role='searchbox']"
        handles = await page.query_selector_all(selector)
        visible = []
        for handle in handles:
            box = await handle.bounding_box()
            if box and box["width"] >= 2 and box["height"] >= 2:
                visible.append(handle)
        index = int(target_id) - 1
        if index < 0 or index >= len(visible):
            return None
        return visible[index]

    def _pages(self):
        if self._context is None:
            return []
        try:
            return [page for page in self._context.pages if not page.is_closed()]
        except Exception:
            return []

    def _id_for(self, page) -> str:
        key = id(page)
        if key not in self._ids:
            self._ids[key] = str(len(self._ids) + 1)
        return self._ids[key]

    def _page_for(self, tab_id: str):
        for page in self._pages():
            if self._id_for(page) == str(tab_id):
                return page
        return None

    async def _title(self, page) -> str:
        try:
            return await page.title()
        except Exception:
            return ""

    def _accessibility_names(self, snapshot) -> dict:
        names = {}
        def walk(node):
            if not isinstance(node, dict):
                return
            role = str(node.get("role") or "")
            name = str(node.get("name") or "")
            if role and name and role not in names:
                names[role] = name
            for child in node.get("children") or []:
                walk(child)
        walk(snapshot or {})
        return names

    def _error(self, exc: Exception) -> dict:
        text = str(exc).lower()
        if "timeout" in text:
            return {"code": "timeout"}
        if "closed" in text or "target closed" in text:
            return {"code": "closed"}
        return {"code": "failed"}
