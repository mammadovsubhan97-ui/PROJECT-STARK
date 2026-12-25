"""Run bounded public research through the isolated browser session.

Search and page reads use the existing Chrome driver. Access restrictions,
timeouts, cancellation, and revoked permission stop the run. Page text is
never treated as an instruction.
"""

import asyncio
import time

from browser_policy import allowed_url, sanitize_untrusted
from research_policy import (
    RESEARCH_TIMEOUT_S,
    access_blocked,
    compare_sources,
    coverage_gaps,
    extract_source,
    follow_up_queries,
    format_research,
    independent_hits,
    keep_entity_sources,
    is_follow_up,
    plan_queries,
    research_limits,
    search_url,
    select_hits,
    source_relevant,
)


class ResearchSession:
    def __init__(self, browser):
        self.browser = browser
        self.cancelled = False
        self.running = False
        self.last_request = ""
        self.last_sources = []
        self.last_result = ""
        self.progress = ""
        self.last_mode = "quick"

    def cancel(self):
        self.cancelled = True
        self.progress = "cancelled"

    def clear(self):
        self.cancel()
        self.running = False
        self.last_request = ""
        self.last_sources = []
        self.last_result = ""
        self.progress = ""
        self.last_mode = "quick"

    async def run(
        self,
        request: str,
        follow_up: bool = False,
        authorized=None,
        timeout: float = None,
        depth: str = "",
    ) -> str:
        limits = research_limits(request, depth)
        timeout = limits["timeout"] if timeout is None else timeout
        self.cancelled = False
        self.running = True
        started = time.monotonic()
        try:
            return await asyncio.wait_for(
                self._run(request, follow_up, authorized, started, timeout, depth),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            self.progress = "timeout"
            return (
                "The research timed out. Say that. Do not invent sources or claim the pages were retrieved."
            )
        finally:
            self.running = False

    async def _run(self, request, follow_up, authorized, started, timeout, depth) -> str:
        if authorized is not None and not authorized():
            return "Computer control is off. Ask him to allow it. Do not research or invent sources."
        text = " ".join(str(request or "").split())
        if not text:
            return "Ask for a clearer research question. Do not invent one."
        limits = research_limits(text, depth)
        self.last_mode = limits["name"]
        if is_follow_up(text, follow_up) and self.last_sources:
            self.progress = "follow-up"
            comparison = compare_sources(self.last_sources, text if text else self.last_request)
            if not comparison.get("sources"):
                comparison = compare_sources(self.last_sources, self.last_request)
            result = format_research(
                text,
                comparison,
                progress="answered from the last retrieved sources",
                mode=self.last_mode,
            )
            self.last_result = result
            return result
        queries = plan_queries(text, limits["name"])
        if not queries:
            return "Ask for a clearer research question. Do not invent one."
        self.progress = "planning"
        print(f"[RESEARCH] planning {len(queries)} {limits['name']} queries", flush=True)
        sources, search_error = await self._collect(text, queries, limits, authorized, started, timeout)
        if self._is_stop(search_error):
            return search_error
        follow_budget = limits["follow_ups"]
        while follow_budget > 0:
            gaps = coverage_gaps(text, sources)
            if not gaps:
                break
            extra = follow_up_queries(text, gaps, limits["name"])
            if not extra:
                break
            stopped = self._stopped(authorized, started, timeout)
            if stopped:
                return stopped
            self.progress = "follow-up-search"
            print(f"[RESEARCH] coverage follow-up for {', '.join(gaps)}", flush=True)
            extra_limits = dict(limits)
            extra_limits["sources"] = limits["sources"] + 2
            more, error = await self._collect(text, extra, extra_limits, authorized, started, timeout, existing=sources)
            if self._is_stop(error):
                return error
            if error:
                search_error = error
            sources = keep_entity_sources(more, text, limits["sources"])
            follow_budget -= 1
        if not sources:
            self.progress = "unavailable"
            if search_error:
                return search_error
            return (
                "No public search results were retrieved. Say that. "
                "Do not invent sources, quotations, or claim a page was read."
            )
        sources = keep_entity_sources(sources, text, limits["sources"])
        self.progress = "comparing"
        print(f"[RESEARCH] comparing {len(sources)} sources", flush=True)
        comparison = compare_sources(sources, text)
        result = format_research(
            text,
            comparison,
            progress="retrieved and compared public pages",
            mode=limits["name"],
        )
        self.last_request = text
        self.last_sources = comparison.get("sources") or sources
        self.last_result = result
        self.progress = "done"
        return result

    async def _collect(self, request, queries, limits, authorized, started, timeout, existing=None):
        hits = []
        search_error = ""
        sources = list(existing or [])
        seen_urls = {item.get("url") for item in sources}
        for query in queries:
            stopped = self._stopped(authorized, started, timeout)
            if stopped:
                return sources, stopped
            self.progress = "searching"
            print("[RESEARCH] searching", flush=True)
            found, error = await self._search(query, request, limits["hits"])
            if error:
                search_error = error
            for item in found:
                if item["url"] not in {hit["url"] for hit in hits} and item["url"] not in seen_urls:
                    hits.append(item)
        hits = select_hits(hits, request, limits["sources"])
        for hit in hits:
            if len(sources) >= limits["sources"]:
                break
            stopped = self._stopped(authorized, started, timeout)
            if stopped:
                return sources, stopped
            self.progress = "reading"
            print(f"[RESEARCH] reading {hit['host']}", flush=True)
            source = await self._retrieve(hit["url"], limits["text"])
            if source and source.get("retrieved") and source_relevant(source, request):
                sources.append(source)
                seen_urls.add(source["url"])
        return sources, search_error

    def _stopped(self, authorized, started, timeout) -> str:
        if self.cancelled:
            return "The research was cancelled. Say that. Do not invent sources or claim it finished."
        if authorized is not None and not authorized():
            return "Computer control was revoked. Say that. Do not continue the research or invent sources."
        if time.monotonic() - started >= timeout:
            return "The research timed out. Say that. Do not invent sources or claim the pages were retrieved."
        return ""

    def _is_stop(self, message: str) -> bool:
        text = (message or "").lower()
        return text.startswith("the research was cancelled") or text.startswith("computer control was revoked") or text.startswith("the research timed out")

    async def _search(self, query: str, request: str, limit: int):
        blocked = False
        for engine in ("bing", "wikipedia", "duckduckgo", "google"):
            url = search_url(query, engine)
            if not url:
                continue
            opened = await self._driver().navigate(url)
            if opened.get("code") != "ok":
                continue
            page = await self._search_page()
            if page.get("code") != "ok":
                continue
            text = sanitize_untrusted(page.get("text") or "")
            title = sanitize_untrusted(page.get("title") or "")
            if access_blocked(text) or access_blocked(title):
                blocked = True
                print(f"[RESEARCH] {engine} blocked the search", flush=True)
                continue
            hits = independent_hits(page.get("links") or [], request=request, limit=limit)
            current = allowed_url(page.get("url") or "")
            if current and "wikipedia.org/wiki/" in current:
                hits = independent_hits(
                    [{"name": title or "Wikipedia", "href": current}] + (page.get("links") or []),
                    request=request,
                    limit=limit,
                )
            if hits:
                return hits, ""
        if blocked:
            return [], (
                "The search page asked for a CAPTCHA or blocked access. "
                "Say that. Do not bypass it, and do not invent results."
            )
        return [], ""

    async def _search_page(self) -> dict:
        driver = self._driver()
        reader = getattr(driver, "links", None)
        if reader:
            page = await reader()
            if page.get("code") == "ok":
                return page
        return await driver.read()

    async def _retrieve(self, url: str, text_limit: int):
        safe = allowed_url(url)
        if not safe:
            return None
        opened = await self._driver().navigate(safe)
        if opened.get("code") != "ok":
            return None
        reader = self._driver().read
        try:
            page = await reader(full=True)
        except TypeError:
            page = await reader()
        if page.get("code") != "ok":
            return None
        if access_blocked(page.get("text") or "") or access_blocked(page.get("title") or ""):
            return None
        source = extract_source(page, text_limit=text_limit)
        if not source.get("retrieved"):
            return None
        return source

    def _driver(self):
        return getattr(self.browser, "driver", self.browser)
