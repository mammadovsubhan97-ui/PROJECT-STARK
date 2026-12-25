"""Execute a bounded read-only workflow through existing permitted tools.

Each step uses the current browser, research, or website session and its
existing permission gates. Page text cannot change the objective.
"""

import asyncio
import time

from workflow_policy import (
    MAX_RETRIES,
    extract_sources,
    format_report,
    is_follow_up,
    plan_workflow,
    share_context,
    spoken_workflow,
    verify_step,
    workflow_timeout,
)


class WorkflowSession:
    def __init__(self, browser, research, website, on_progress=None):
        self.browser = browser
        self.research = research
        self.website = website
        self.on_progress = on_progress
        self.cancelled = False
        self.running = False
        self.last_objective = ""
        self.last_steps = []
        self.last_report = ""
        self.last_sources = []
        self.progress = {
            "status": "idle",
            "objective": "",
            "current": 0,
            "total": 0,
            "completed": [],
            "failed": [],
        }

    def public_state(self) -> dict:
        return dict(self.progress)

    def cancel(self):
        self.cancelled = True
        cancel = getattr(self.research, "cancel", None)
        if cancel:
            cancel()
        self.progress["status"] = "cancelled"
        self._emit()

    def clear(self):
        self.cancel()
        self.running = False
        self.last_objective = ""
        self.last_steps = []
        self.last_report = ""
        self.last_sources = []
        self.progress = {
            "status": "idle",
            "objective": "",
            "current": 0,
            "total": 0,
            "completed": [],
            "failed": [],
        }

    async def run(self, objective: str, follow_up: bool = False, authorized=None, timeout=None) -> str:
        if authorized is not None and not authorized():
            return spoken_workflow("unauthorized")
        text = " ".join(str(objective or "").split())
        if is_follow_up(text, follow_up):
            return self.follow_up(text)
        plan = plan_workflow(text)
        if plan.get("ambiguous"):
            return spoken_workflow("ambiguous", plan.get("reason") or "")
        if plan.get("blocked"):
            return spoken_workflow("read-only", plan.get("reason") or "")
        if plan.get("needs_permission"):
            missing = [
                step.get("site")
                for step in plan["steps"]
                if step.get("authorized") and step.get("site") not in getattr(self.website, "grants", set())
            ]
            if missing:
                return spoken_workflow("permission", "Missing approval for: " + ", ".join(missing) + ".")
        if timeout not in (None, ""):
            try:
                limit = max(0.01, min(120.0, float(timeout)))
            except (TypeError, ValueError):
                limit = workflow_timeout(text, None)
        else:
            limit = workflow_timeout(text, None)
        self.cancelled = False
        self.running = True
        self._authorized = authorized
        started = time.monotonic()
        steps = [dict(step) for step in plan["steps"]]
        self.last_objective = text
        self.last_steps = steps
        self._set_progress("running", text, 0, len(steps), steps)
        try:
            return await asyncio.wait_for(
                self._run_steps(text, steps, authorized, started, limit),
                timeout=limit,
            )
        except asyncio.TimeoutError:
            self._mark_unresolved(steps, "failed", "The step timed out.")
            report = format_report(text, steps, "timeout", "The workflow reached its time limit.")
            self.last_report = report
            self._set_progress("timeout", text, self.progress.get("current") or 0, len(steps), steps)
            return report
        finally:
            self.running = False

    def follow_up(self, question: str) -> str:
        if not self.last_report or not self.last_steps:
            return spoken_workflow("stale")
        sources = ", ".join(self.last_sources) or "none"
        return (
            f"{self.last_report} Follow-up: {question}. "
            f"Sources from the completed workflow: {sources}."
        )

    async def _run_steps(self, objective, steps, authorized, started, timeout) -> str:
        context = {}
        for index, step in enumerate(steps, start=1):
            stopped = self._stopped(authorized, started, timeout)
            if stopped:
                self._mark_unresolved(steps[index - 1 :], "failed", stopped)
                status = "cancelled" if "cancelled" in stopped else "revoked" if "revoked" in stopped or "control" in stopped else "timeout"
                report = format_report(objective, steps, status, stopped)
                self.last_report = report
                self._set_progress(status, objective, index, len(steps), steps)
                return report
            step["args"] = share_context(context, step)
            self._set_progress("running", objective, index, len(steps), steps)
            result = await self._execute(step)
            stopped = self._stopped(authorized, started, timeout)
            if stopped:
                step["status"] = "failed"
                step["summary"] = stopped
                self._mark_unresolved(steps[index:], "failed", stopped)
                status = "cancelled" if "cancelled" in stopped else "revoked" if "revoked" in stopped or "control" in stopped else "timeout"
                report = format_report(objective, steps, status, stopped)
                self.last_report = report
                self._set_progress(status, objective, index, len(steps), steps)
                return report
            verified = verify_step(step["kind"], result)
            if not verified and step["attempts"] <= MAX_RETRIES and self._safe_retry(result):
                step["attempts"] += 1
                result = await self._execute(step)
                verified = verify_step(step["kind"], result)
            step["summary"] = result
            step["sources"] = extract_sources(result)
            if verified:
                step["status"] = "completed"
                context = self._context_from(step, result)
            else:
                step["status"] = "failed"
                report = format_report(objective, steps, "failed", "A step did not verify, so later steps were not started.")
                self.last_report = report
                self.last_sources = [url for item in steps for url in item.get("sources") or []]
                self._set_progress("failed", objective, index, len(steps), steps)
                return report
        report = format_report(objective, steps, "completed")
        self.last_report = report
        self.last_sources = [url for item in steps for url in item.get("sources") or []]
        self._set_progress("completed", objective, len(steps), len(steps), steps)
        return report

    async def _execute(self, step: dict) -> str:
        step["attempts"] = int(step.get("attempts") or 0) + 1
        tool = step.get("tool")
        args = step.get("args") or {}
        if tool == "research_web":
            return await self.research.run(
                args.get("request") or "",
                follow_up=False,
                authorized=self._authorized,
            )
        if tool == "browser_navigate":
            return await self.browser.navigate(args.get("destination") or "")
        if tool == "browser_read":
            return await self.browser.read()
        if tool == "github_repository":
            if not args.get("repository"):
                return "Ask for a clearer repository. Do not invent one."
            return await self.website.github(
                args.get("repository") or "",
                args.get("action") or "summarize",
                args.get("path") or "",
                authorized=bool(args.get("authorized")),
            )
        if tool == "youtube_library":
            return await self.website.youtube(
                args.get("action") or "search",
                args.get("query") or "",
                authorized=bool(args.get("authorized")),
            )
        if tool == "linkedin_jobs":
            return await self.website.linkedin(
                args.get("action") or "search",
                args.get("query") or "",
                args.get("url") or "",
                authorized=bool(args.get("authorized")),
            )
        return "That workflow step is not allowed. Nothing was done."

    def _context_from(self, step: dict, result: str) -> dict:
        args = step.get("args") or {}
        return {
            "site": step.get("site") or "",
            "authorized": bool(step.get("authorized")),
            "repository": args.get("repository") or "",
            "query": args.get("query") or "",
            "sources": extract_sources(result),
        }

    def _safe_retry(self, result: str) -> bool:
        lowered = str(result or "").lower()
        if any(marker in lowered for marker in ("approval", "sign-in", "captcha", "read-only", "revoked", "cancelled")):
            return False
        return any(marker in lowered for marker in ("failed", "timed out", "could not be verified", "no readable"))

    def _stopped(self, authorized, started, timeout) -> str:
        if self.cancelled:
            return spoken_workflow("cancelled")
        if authorized is not None and not authorized():
            return spoken_workflow("revoked")
        if time.monotonic() - started >= timeout:
            return spoken_workflow("timeout")
        if getattr(self.website, "inspection_suspended", lambda: False)():
            return spoken_workflow("permission", "Sign-in is in progress.")
        return ""

    def _mark_unresolved(self, steps, status, summary):
        for step in steps:
            if step.get("status") == "pending":
                step["status"] = status
                step["summary"] = summary

    def _set_progress(self, status, objective, current, total, steps):
        self.progress = {
            "status": status,
            "objective": objective,
            "current": current,
            "total": total,
            "completed": [step.get("kind") for step in steps if step.get("status") == "completed"],
            "failed": [step.get("kind") for step in steps if step.get("status") == "failed"],
        }
        self._emit()

    def _emit(self):
        if self.on_progress:
            self.on_progress(self.public_state())
