"""Keep one isolated browser session and verify each action.

The driver owns Chrome. This module checks permission-independent page state,
rejects stale targets, and never treats page text as an instruction.
"""

from browser_policy import (
    allowed_url,
    classify_target,
    clean_query,
    match_target,
    same_target,
    sanitize_untrusted,
    sensitive_action,
    spoken_browser,
    untrusted_note,
)


class BrowserSession:
    def __init__(self, driver):
        self.driver = driver
        self.snapshot = None
        self.last_url = ""
        self.last_tab = ""

    async def close(self):
        self.snapshot = None
        self.last_url = ""
        self.last_tab = ""
        closer = getattr(self.driver, "close", None)
        if closer:
            await closer()

    async def navigate(self, destination: str) -> str:
        url = allowed_url(destination)
        if not url:
            return spoken_browser("rejected")
        result = await self.driver.navigate(url)
        return self._verified_page(result, expected=url)

    async def tabs(self, action: str, tab: str = "", destination: str = "") -> str:
        action = str(action or "").strip().lower()
        if action == "list":
            listed = await self.driver.list_tabs()
            if listed.get("code") != "ok":
                return spoken_browser(listed.get("code") or "failed")
            return self._speak_tabs(listed.get("tabs") or [])
        if action == "open":
            url = allowed_url(destination) if destination else "https://example.com/"
            if destination and not url:
                return spoken_browser("rejected")
            result = await self.driver.open_tab(url)
            self.snapshot = None
            return self._verified_page(result, expected=url)
        if action in {"switch", "close"}:
            if not str(tab or "").strip():
                return spoken_browser("empty")
            if action == "switch":
                result = await self.driver.switch_tab(str(tab).strip())
            else:
                result = await self.driver.close_tab(str(tab).strip())
            self.snapshot = None
            if result.get("code") != "ok":
                return spoken_browser(result.get("code") or "failed")
            if action == "close" and not result.get("url"):
                return "The tab is closed. No browser tab remains open."
            return self._verified_page(result)
        return spoken_browser("empty")

    async def history(self, action: str) -> str:
        action = str(action or "").strip().lower()
        if action not in {"back", "forward", "refresh"}:
            return spoken_browser("empty")
        result = await self.driver.history(action)
        self.snapshot = None
        return self._verified_page(result)

    async def read(self) -> str:
        page = await self.driver.read()
        if page.get("code") != "ok":
            return spoken_browser(page.get("code") or "failed")
        title = sanitize_untrusted(page.get("title") or "", 160)
        headings = [sanitize_untrusted(item, 120) for item in (page.get("headings") or [])[:12]]
        text = sanitize_untrusted(page.get("text") or "")
        links = []
        for item in (page.get("links") or [])[:12]:
            if not isinstance(item, dict):
                continue
            label = sanitize_untrusted(item.get("name") or "", 80)
            href = allowed_url(item.get("href") or "")
            if label:
                links.append(f"{label}" + (f" ({href})" if href else ""))
        parts = [
            untrusted_note(),
            f"Title: {title or 'untitled'}.",
            f"Address: {page.get('url') or 'unknown'}.",
        ]
        if headings:
            parts.append("Headings: " + "; ".join(headings) + ".")
        if text:
            parts.append("Visible text: " + text)
        if links:
            parts.append("Links: " + "; ".join(links) + ".")
        return " ".join(parts)

    async def inspect(self) -> str:
        page = await self.driver.inspect()
        if page.get("code") != "ok":
            return spoken_browser(page.get("code") or "failed")
        targets = []
        for index, item in enumerate(page.get("targets") or [], start=1):
            if not isinstance(item, dict):
                continue
            name = sanitize_untrusted(item.get("name") or "", 80)
            role = str(item.get("role") or item.get("tag") or "control")
            kind = classify_target(role, name, item.get("input_type") or "", item.get("tag") or "")
            targets.append({
                "id": str(item.get("id") or index),
                "role": role,
                "name": name,
                "kind": kind,
                "input_type": str(item.get("input_type") or ""),
            })
        self.snapshot = {
            "url": page.get("url") or "",
            "tab": page.get("tab") or "",
            "targets": targets,
        }
        self.last_url = self.snapshot["url"]
        self.last_tab = self.snapshot["tab"]
        if not targets:
            return "No verified button, link, or input field is listed on this page. " + untrusted_note()
        lines = [f"id={item['id']} {item['kind']} {item['role']} {item['name']}".strip() for item in targets]
        return (
            f"Verified targets on {page.get('url') or 'the current page'}: "
            + "; ".join(lines)
            + ". "
            + untrusted_note()
        )

    async def act(self, target: str, action: str, text: str = "", approved: bool = False) -> str:
        action = str(action or "").strip().lower()
        if action not in {"click", "type"}:
            return spoken_browser("empty")
        page = await self.driver.current()
        if page.get("code") != "ok":
            return spoken_browser(page.get("code") or "failed")
        stored = match_target(self.snapshot, target, page.get("url") or "", page.get("tab") or "")
        if stored is None:
            if self.snapshot and (
                self.snapshot.get("url") != page.get("url") or self.snapshot.get("tab") != page.get("tab")
            ):
                return spoken_browser("stale")
            return spoken_browser("missing-target")
        live = await self.driver.find_target(stored["id"])
        if live.get("code") != "ok" or not same_target(stored, live.get("target") or {}):
            return spoken_browser("stale")
        kind = stored.get("kind") or classify_target(stored.get("role"), stored.get("name"), stored.get("input_type"))
        if kind == "password":
            return spoken_browser("password")
        if sensitive_action(kind, action) and not approved:
            return spoken_browser("needs-approval")
        if action == "type":
            typed = str(text or "")
            if not typed or len(typed) > 200:
                return spoken_browser("empty")
            result = await self.driver.type_target(stored["id"], typed)
            if result.get("code") != "ok":
                return spoken_browser(result.get("code") or "failed")
            if str(result.get("value") or "") != typed:
                return spoken_browser("unverified")
            return f"The text is entered in {stored.get('name') or 'the field'}. The field value matches."
        result = await self.driver.click_target(stored["id"])
        self.snapshot = None
        if result.get("code") != "ok":
            return spoken_browser(result.get("code") or "failed")
        verified = self._verified_page(result)
        if verified.startswith("The browser"):
            return verified
        return f"{stored.get('name') or 'The control'} was clicked. {verified}"

    async def find(self, query: str) -> str:
        needle = clean_query(query)
        if not needle:
            return spoken_browser("empty")
        page = await self.driver.read()
        if page.get("code") != "ok":
            return spoken_browser(page.get("code") or "failed")
        haystack = sanitize_untrusted(
            " ".join(
                [page.get("title") or "", " ".join(page.get("headings") or []), page.get("text") or ""]
            )
        )
        lowered = haystack.lower()
        key = needle.lower()
        hits = []
        start = 0
        while len(hits) < 5:
            index = lowered.find(key, start)
            if index < 0:
                break
            left = max(0, index - 40)
            right = min(len(haystack), index + len(needle) + 40)
            hits.append(haystack[left:right].strip())
            start = index + len(needle)
        if not hits:
            return f"No visible match for {needle} on this page. " + untrusted_note()
        return (
            f"Visible matches for {needle}: "
            + " | ".join(hits)
            + ". "
            + untrusted_note()
        )

    def _verified_page(self, result: dict, expected: str = "") -> str:
        if not isinstance(result, dict):
            return spoken_browser("failed")
        code = result.get("code") or "failed"
        if code != "ok":
            return spoken_browser(code)
        url = allowed_url(result.get("url") or "")
        title = sanitize_untrusted(result.get("title") or "", 160)
        if not url:
            return spoken_browser("unverified")
        if expected and url.rstrip("/") != expected.rstrip("/") and not url.startswith(expected.rstrip("/")):
            # Redirects to another public page are allowed only when the live address is still public.
            if not allowed_url(url):
                return spoken_browser("rejected")
        tab = result.get("tab") or ""
        self.last_url = url
        self.last_tab = tab
        shown = title or url
        return f"The page is open. Title: {shown}. Address: {url}."

    def _speak_tabs(self, tabs) -> str:
        if not tabs:
            return "No browser tab is open."
        lines = []
        for item in tabs:
            if not isinstance(item, dict):
                continue
            mark = " current" if item.get("current") else ""
            title = sanitize_untrusted(item.get("title") or "untitled", 80)
            url = item.get("url") or ""
            lines.append(f"tab {item.get('id')}{mark}: {title} {url}".strip())
        return "Open tabs: " + "; ".join(lines) + "."


class MemoryDriver:
    """In-memory pages for safe tests. This does not start Chrome."""

    def __init__(self, pages=None):
        self.pages = pages or {}
        self.tabs = []
        self.current_id = ""
        self.next_id = 1
        self.closed = False
        self.fail_next = ""

    async def close(self):
        self.closed = True
        self.tabs = []
        self.current_id = ""

    async def navigate(self, url: str) -> dict:
        if self.fail_next:
            code = self.fail_next
            self.fail_next = ""
            return {"code": code}
        if not self.tabs:
            return await self.open_tab(url)
        tab = self._tab()
        tab["history"] = tab["history"][: tab["index"] + 1]
        tab["history"].append(url)
        tab["index"] = len(tab["history"]) - 1
        tab["url"] = url
        tab["typed"] = {}
        return self._page_result(tab)

    async def list_tabs(self) -> dict:
        return {
            "code": "ok",
            "tabs": [
                {
                    "id": tab["id"],
                    "title": self._content(tab).get("title") or "",
                    "url": tab["url"],
                    "current": tab["id"] == self.current_id,
                }
                for tab in self.tabs
            ],
        }

    async def open_tab(self, url: str) -> dict:
        tab_id = str(self.next_id)
        self.next_id += 1
        tab = {"id": tab_id, "url": url, "history": [url], "index": 0, "typed": {}}
        self.tabs.append(tab)
        self.current_id = tab_id
        return self._page_result(tab)

    async def switch_tab(self, tab_id: str) -> dict:
        tab = self._find(tab_id)
        if tab is None:
            return {"code": "missing-tab"}
        self.current_id = tab["id"]
        return self._page_result(tab)

    async def close_tab(self, tab_id: str) -> dict:
        tab = self._find(tab_id)
        if tab is None:
            return {"code": "missing-tab"}
        self.tabs = [item for item in self.tabs if item["id"] != tab_id]
        if self.current_id == tab_id:
            self.current_id = self.tabs[-1]["id"] if self.tabs else ""
        if not self.tabs:
            return {"code": "ok", "url": "", "title": "", "tab": ""}
        return self._page_result(self._tab())

    async def history(self, action: str) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "no-session"}
        if action == "back":
            if tab["index"] <= 0:
                return {"code": "failed"}
            tab["index"] -= 1
        elif action == "forward":
            if tab["index"] >= len(tab["history"]) - 1:
                return {"code": "failed"}
            tab["index"] += 1
        tab["url"] = tab["history"][tab["index"]]
        tab["typed"] = {}
        return self._page_result(tab)

    async def current(self) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "no-session"}
        return self._page_result(tab)

    async def read(self, full: bool = False) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "no-session"}
        content = self._content(tab)
        text = content.get("text") or ""
        if not full:
            text = text[:4000]
        return {
            "code": "ok",
            "url": tab["url"],
            "tab": tab["id"],
            "title": content.get("title") or "",
            "headings": list(content.get("headings") or []),
            "text": text,
            "links": list(content.get("links") or []),
            "published": content.get("published") or "",
            "accessed": content.get("accessed") or "",
        }

    async def links(self) -> dict:
        page = await self.read()
        if page.get("code") != "ok":
            return page
        page["links"] = list(page.get("links") or [])
        return page

    async def inspect(self) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "no-session"}
        content = self._content(tab)
        return {
            "code": "ok",
            "url": tab["url"],
            "tab": tab["id"],
            "targets": list(content.get("targets") or []),
        }

    async def find_target(self, target_id: str) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "closed"}
        for item in self._content(tab).get("targets") or []:
            if str(item.get("id")) == str(target_id):
                name = item.get("name") or ""
                role = item.get("role") or item.get("tag") or ""
                kind = classify_target(role, name, item.get("input_type") or "", item.get("tag") or "")
                return {
                    "code": "ok",
                    "target": {"id": str(item.get("id")), "role": role, "name": name, "kind": kind},
                }
        return {"code": "missing-target"}

    async def click_target(self, target_id: str) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "closed"}
        content = self._content(tab)
        for item in content.get("targets") or []:
            if str(item.get("id")) == str(target_id) and item.get("href"):
                return await self.navigate(item["href"])
        return self._page_result(tab)

    async def type_target(self, target_id: str, text: str) -> dict:
        tab = self._tab()
        if tab is None:
            return {"code": "closed"}
        tab["typed"][str(target_id)] = text
        return {"code": "ok", "value": tab["typed"][str(target_id)]}

    def replace_targets(self, url: str, targets):
        page = dict(self.pages.get(url) or {})
        page["targets"] = targets
        self.pages[url] = page

    def _tab(self):
        return self._find(self.current_id)

    def _find(self, tab_id: str):
        for tab in self.tabs:
            if tab["id"] == tab_id:
                return tab
        return None

    def _content(self, tab) -> dict:
        return self.pages.get(tab["url"]) or {"title": tab["url"], "headings": [], "text": "", "links": [], "targets": []}

    def _page_result(self, tab) -> dict:
        content = self._content(tab)
        return {
            "code": "ok",
            "url": tab["url"],
            "title": content.get("title") or "",
            "tab": tab["id"],
        }
