import asyncio
import unittest

from browser_driver import PlaywrightChromeDriver
from browser_session import BrowserSession, MemoryDriver
from website_policy import still_on_login
from website_session import WebsiteSession
from workflow_policy import verify_step
from workflow_session import WorkflowSession


def run(coro):
    return asyncio.run(coro)


class FailingContext:
    async def close(self):
        raise RuntimeError("context close failed")

    @property
    def pages(self):
        return []

    async def new_page(self):
        raise RuntimeError("no page")


class FakePlaywright:
    def __init__(self):
        self.stopped = False

    async def stop(self):
        self.stopped = True


class RecoveringPage:
    def __init__(self):
        self.closed = False
        self.url = "about:blank"

    def is_closed(self):
        return self.closed

    async def close(self):
        self.closed = True


class RecoveringContext:
    def __init__(self):
        self._pages = []
        self.created = 0

    @property
    def pages(self):
        return list(self._pages)

    async def new_page(self):
        self.created += 1
        page = RecoveringPage()
        self._pages.append(page)
        return page

    async def close(self):
        for page in self._pages:
            page.closed = True


class StabilizationTests(unittest.TestCase):
    def test_login_completion_waits_until_the_owner_leaves_the_login_page(self):
        self.assertTrue(still_on_login("github", "https://github.com/login", "Sign in to GitHub"))
        self.assertTrue(still_on_login("youtube", "https://accounts.google.com/ServiceLogin", "Sign in"))
        self.assertFalse(still_on_login("github", "https://github.com/python/cpython", "python/cpython"))
        public = BrowserSession(MemoryDriver(pages={
            "https://github.com/login": {"title": "Sign in to GitHub", "text": "Password field is present.", "links": []},
            "https://github.com/python/cpython": {"title": "python/cpython", "text": "Public repository.", "links": []},
        }))
        authorized = BrowserSession(MemoryDriver(pages={
            "https://github.com/login": {"title": "Sign in to GitHub", "text": "Password field is present.", "links": []},
            "https://github.com/python/cpython": {"title": "python/cpython", "text": "Authorized repository.", "links": []},
        }))
        session = WebsiteSession(public, authorized, github_fetch=lambda path, raw=False: {"code": "missing"})
        run(session.access("authorize", "github", approved=True))
        unfinished = run(session.access("login_complete", "github", approved=True))
        self.assertIn("Sign-in is not finished", unfinished)
        self.assertNotIn("github", session.grants)
        self.assertTrue(session.inspection_suspended())
        self.assertNotIn("Password field", unfinished)
        run(authorized.navigate("https://github.com/python/cpython"))
        finished = run(session.access("login_complete", "github", approved=True))
        self.assertIn("read-only", finished)
        self.assertIn("github", session.grants)

    def test_unverified_github_failures_are_not_reported_as_success(self):
        failure = "That page needs a signed-in session. The public GitHub API did not return that repository."
        self.assertFalse(verify_step("github", failure))
        self.assertFalse(verify_step("github", "The README was not retrieved."))
        success = "Repository python/cpython is public. Address: https://github.com/python/cpython."
        self.assertTrue(verify_step("github", success))
        public = BrowserSession(MemoryDriver())
        website = WebsiteSession(public, BrowserSession(MemoryDriver()), github_fetch=lambda path, raw=False: {"code": "missing"})
        workflow = WorkflowSession(public, None, website)
        result = run(workflow.run("Summarize private/secret", authorized=lambda: True))
        self.assertIn("Final status: failed", result)
        self.assertNotIn("Final status: completed", result)

    def test_browser_close_stops_playwright_when_context_close_fails(self):
        driver = PlaywrightChromeDriver(headless=True)
        playwright = FakePlaywright()
        driver._context = FailingContext()
        driver._playwright = playwright
        run(driver.close())
        self.assertTrue(playwright.stopped)
        self.assertIsNone(driver._context)
        self.assertIsNone(driver._playwright)

    def test_a_session_with_every_tab_closed_opens_a_new_page(self):
        driver = PlaywrightChromeDriver(headless=True)
        context = RecoveringContext()
        closed = RecoveringPage()
        closed.closed = True
        driver._context = context
        driver._page = closed
        ready = run(driver._ready())
        self.assertFalse(isinstance(ready, dict))
        self.assertFalse(ready.is_closed())
        self.assertEqual(context.created, 1)
        self.assertIs(driver._context, context)


if __name__ == "__main__":
    unittest.main()
