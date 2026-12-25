"""Coding project session.

The owner grants CODE and chooses one folder. CODE stays read-only unless
CODE WRITE is separately granted. Writes happen only after the owner
approves one exact preview. Every operation revalidates the grant and
confines paths to that folder.
"""

import asyncio
import json
import os
import re
import subprocess
import threading
from pathlib import Path

import code_edit
import code_run
from code_debug import analyze_execution, describe_report, repair_allowed, verify_repair
from code_dev import MAX_PLAN_REPAIRS, build_plan, describe_plan, final_report, mark_task, next_action
from code_edit import apply_proposal, build_proposal, describe_proposal, file_fingerprint, parse_change_request, undo_proposal
from code_run import build_run_preview, build_site_preview, build_test_preview, describe_run, execute_preview, stop_process
from code_test import describe_inspect, explain_failures, inspect_tests, is_test_path, parse_test_result
from code_policy import (
    BLOCKED_HOME_NAMES,
    DEFAULT_TIMEOUT_S,
    MAX_FILE_BYTES,
    MAX_LINE_CHARS,
    MAX_SEARCH_FILES,
    MAX_SEARCH_HITS,
    MAX_TREE_ENTRIES,
    SELECT_TIMEOUT_S,
    blocked_file,
    language_for,
    readable_source,
    skipped_dir,
    spoken_code,
    untrusted_code_note,
)
from memory_db import redact_secrets
from path_guard import PathAccessError, confine, real_directory

_FUNC = re.compile(
    r"^\s*(?:async\s+)?(?:def|function|class|fn|func|export\s+(?:async\s+)?function)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.M,
)
_BUG_MARKERS = (
    (re.compile(r"\beval\s*\("), "uses eval"),
    (re.compile(r"\bexec\s*\("), "uses exec"),
    (re.compile(r"except\s*:"), "bare except"),
    (re.compile(r"TODO|FIXME|XXX"), "unfinished marker"),
    (re.compile(r"password\s*="), "password assignment"),
)


class CodeSession:
    def __init__(self, on_state=None, git_run=None, pick_timeout=SELECT_TIMEOUT_S, on_run_complete=None):
        self.on_state = on_state
        self.on_run_complete = on_run_complete
        self.git_run = git_run or default_git_run
        self.pick_timeout = pick_timeout
        self.state_seq = 0
        self.active_run_id = ""
        self.authorized = False
        self.write_authorized = False
        self.run_authorized = False
        self.root = None
        self.name = ""
        self.cancelled = False
        self.running = False
        self.last_summary = ""
        self.proposal = None
        self.last_write = None
        self.run_preview = None
        self.run_output = None
        self.run_history = []
        self.website_preview = ""
        self.website_preview_id = ""
        self.debug_report = None
        self.debug_baseline = None
        self.debug_expected = ""
        self.repair_attempts = 0
        self.test_inspect = None
        self.test_report = None
        self.development_plan = None
        self.development_report = None
        self.run_cancelled = False
        self.run_holder = {"process": None}
        self._run_thread = None
        self._select_future = None

    def public_state(self) -> dict:
        inspect = self._safe_inspect() if self.root and self.authorized else {}
        git = self._safe_git() if self.root and self.authorized else {}
        tree = []
        if self.root and self.authorized:
            try:
                tree = self._tree(".", limit=80)
            except Exception:
                tree = []
        self.state_seq += 1
        executing = bool(self.run_output and self.run_output.get("status") == "running")
        return {
            "seq": self.state_seq,
            "authorized": bool(self.authorized),
            "write_authorized": bool(self.write_authorized),
            "run_authorized": bool(self.run_authorized),
            "active": bool(self.root),
            "name": self.name,
            "read_only": not bool(self.write_authorized),
            "language": inspect.get("language") or "",
            "languages": inspect.get("languages") or [],
            "framework": inspect.get("framework") or "",
            "frameworks": inspect.get("frameworks") or [],
            "branch": git.get("branch") or "",
            "tree": tree,
            "running": bool(self.running),
            "proposal": self._public_proposal(),
            "workspace": self.name,
            "undo_id": (self.last_write or {}).get("id") or "",
            "run_preview": self._public_run_preview(),
            "run_output": self.run_output,
            "run_history": list(self.run_history[-8:]),
            "website_preview": self.website_preview,
            "website_preview_id": self.website_preview_id,
            "executing": executing,
            "last_run": self.run_output,
            "debug_report": self._public_debug_report(),
            "test_inspect": self.test_inspect,
            "test_report": self.test_report,
            "development_plan": self.development_plan,
            "development_report": self.development_report,
        }

    def grant(self):
        self.authorized = True
        self._emit()

    def grant_write(self):
        if not self.authorized:
            return
        self.write_authorized = True
        self._emit()

    def grant_run(self):
        if not self.authorized:
            return
        self.run_authorized = True
        self._emit()

    def revoke_write(self):
        self.write_authorized = False
        self.proposal = None
        self._emit()

    def revoke_run(self):
        self.run_authorized = False
        self.run_preview = None
        self.website_preview = ""
        self.website_preview_id = ""
        self._clear_debug()
        self._clear_tests()
        self._clear_plan()
        self.stop_run()
        self._emit()

    def revoke(self):
        self.authorized = False
        self.write_authorized = False
        self.run_authorized = False
        self.proposal = None
        self.last_write = None
        self.run_preview = None
        self.website_preview = ""
        self.website_preview_id = ""
        self._clear_debug()
        self._clear_tests()
        self._clear_plan()
        self.stop_run()
        self.close_project()
        self.cancel()
        self._finish_select("")
        self._emit()

    def close_project(self):
        self.root = None
        self.name = ""
        self.last_summary = ""
        self.proposal = None
        self.last_write = None
        self.run_preview = None
        self.website_preview = ""
        self.website_preview_id = ""
        self._clear_debug()
        self._clear_tests()
        self._clear_plan()
        self.stop_run()
        self._emit()

    def cancel(self):
        self.cancelled = True
        if self.development_plan and self.development_plan.get("status") == "active":
            self.development_plan = {
                **self.development_plan,
                "status": "cancelled",
                "message": "The development plan was cancelled.",
            }
        self.stop_run()

    def open_project(self, raw_path: str) -> str:
        if not self.authorized:
            return spoken_code("denied")
        chosen = Path(str(raw_path or ""))
        if not raw_path or chosen.is_symlink() or not chosen.is_dir():
            return spoken_code("rejected")
        try:
            root = real_directory(chosen)
        except PathAccessError:
            return spoken_code("rejected")
        if _forbidden_root(root):
            return spoken_code("rejected")
        self.root = root
        self.name = root.name
        self.cancelled = False
        self.proposal = None
        self.last_write = None
        self.run_preview = None
        self.website_preview = ""
        self.website_preview_id = ""
        self._clear_debug()
        self._clear_tests()
        self._clear_plan()
        self.stop_run()
        self._emit()
        mode = "read and approved writes" if self.write_authorized else "read-only"
        return (
            f"Coding project {self.name} is active. Access is {mode}. "
            f"{untrusted_code_note()}"
        )

    def finish_select(self, raw_path: str, cancelled: bool = False):
        if cancelled or not raw_path:
            self._finish_select("")
            return
        self._finish_select(raw_path)

    async def access(self, action: str) -> str:
        wanted = str(action or "").strip().lower()
        if wanted == "revoke":
            self.revoke()
            return spoken_code("revoked")
        if wanted == "status":
            return self.status()
        if not self.authorized:
            return spoken_code("denied")
        if wanted == "close":
            self.close_project()
            return spoken_code("closed")
        if wanted == "select":
            if self.root is not None:
                return (
                    f"{self.status()} The active project was kept. "
                    "Close the project first if he wants to choose a different folder."
                )
            return await self._wait_for_picker()
        return spoken_code("empty")

    def status(self) -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.root:
            return spoken_code("no-project")
        state = self.public_state()
        return (
            f"Coding project {state['name']} is active. "
            f"Access is {'read and approved writes' if state.get('write_authorized') else 'read-only'}. "
            f"Languages: {', '.join(state.get('languages') or []) or state['language'] or 'unknown'}. "
            f"Frameworks: {', '.join(state.get('frameworks') or []) or state['framework'] or 'unknown'}. "
            f"Git branch: {state['branch'] or 'none'}. "
            f"{untrusted_code_note()}"
        )

    async def list_dir(self, folder: str = "") -> str:
        ready = self._ready()
        if ready:
            return ready
        return await self._run(lambda: self._list_text(folder or "."))

    async def read_file(self, relative: str) -> str:
        ready = self._ready()
        if ready:
            return ready
        return await self._run(lambda: self._read_text(relative))

    async def search(self, query: str, kind: str = "reference") -> str:
        ready = self._ready()
        if ready:
            return ready
        return await self._run(lambda: self._search_text(query, kind))

    async def inspect(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        text = await self._run(self._inspect_text)
        self._advance_plan("inspect", "completed", "Architecture inspection finished.")
        return text

    async def git_info(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        return await self._run(self._git_text)

    async def analyze(self, action: str) -> str:
        ready = self._ready()
        if ready:
            return ready
        wanted = str(action or "").strip().lower()
        if wanted == "bugs":
            return await self._run(self._bugs_text)
        if wanted == "summarize":
            return await self._run(self._summary_text)
        return spoken_code("empty")

    def _ready(self) -> str:
        if not self.authorized:
            return spoken_code("denied")
        if self.root is None:
            return spoken_code("no-project")
        try:
            current = real_directory(self.root)
        except PathAccessError:
            self.close_project()
            return spoken_code("rejected")
        if current != self.root:
            self.close_project()
            return spoken_code("rejected")
        return ""

    async def _wait_for_picker(self) -> str:
        loop = asyncio.get_running_loop()
        self._select_future = loop.create_future()
        self._emit({"command": "select"})
        try:
            path = await asyncio.wait_for(self._select_future, timeout=self.pick_timeout)
        except asyncio.TimeoutError:
            self._select_future = None
            return spoken_code("timeout")
        if not path:
            return spoken_code("cancelled")
        return self.open_project(path)

    def _finish_select(self, path: str):
        future = self._select_future
        self._select_future = None
        if future and not future.done():
            future.set_result(path)

    async def _run(self, worker) -> str:
        self.cancelled = False
        self.running = True
        self._emit()
        try:
            result = await asyncio.wait_for(asyncio.to_thread(worker), timeout=DEFAULT_TIMEOUT_S)
            if self.cancelled:
                return spoken_code("cancelled")
            return result
        except asyncio.TimeoutError:
            self.cancelled = True
            return spoken_code("timeout")
        except Exception:
            return spoken_code("failed")
        finally:
            self.running = False
            self._emit()

    def _list_text(self, folder: str) -> str:
        entries = self._tree(folder, limit=MAX_TREE_ENTRIES)
        if not entries:
            return spoken_code("missing")
        lines = [f"{item['kind']} {item['path']}" for item in entries]
        return (
            f"Project {self.name} structure. Read-only. "
            + "; ".join(lines)
            + f". {untrusted_code_note()}"
        )

    def _read_text(self, relative: str) -> str:
        target = self._confine_file(relative)
        if isinstance(target, str):
            return target
        data = target.read_bytes()
        if len(data) > MAX_FILE_BYTES:
            return spoken_code("too-large")
        if b"\x00" in data:
            return spoken_code("binary")
        text = data.decode("utf-8", errors="replace")
        cleaned, _ = redact_secrets(text)
        excerpt = cleaned[:MAX_FILE_BYTES]
        return (
            f"File {relative} in project {self.name}. Read-only. "
            f"{untrusted_code_note()} Content: {excerpt}"
        )

    def _search_text(self, query: str, kind: str) -> str:
        needle = " ".join(str(query or "").split())
        if len(needle) < 2:
            return spoken_code("empty")
        wanted = str(kind or "reference").strip().lower()
        hits = []
        scanned = 0
        for path in self._walk_files():
            if self.cancelled:
                return spoken_code("cancelled")
            scanned += 1
            if scanned > MAX_SEARCH_FILES:
                break
            relative = str(path.relative_to(self.root))
            if wanted == "file" and needle.lower() in path.name.lower():
                hits.append(relative)
            elif wanted != "file":
                text = self._safe_read(path)
                if wanted == "function":
                    for match in _FUNC.finditer(text):
                        if needle.lower() in match.group(1).lower():
                            hits.append(f"{relative}:{match.group(1)}")
                elif needle.lower() in text.lower():
                    hits.append(relative)
            if len(hits) >= MAX_SEARCH_HITS:
                break
        if not hits:
            return f"No match for {needle} in project {self.name}. Do not invent one. {untrusted_code_note()}"
        return (
            f"Search matches in project {self.name}: "
            + "; ".join(hits)
            + f". {untrusted_code_note()}"
        )

    def _inspect_text(self) -> str:
        info = self._safe_inspect()
        deps = ", ".join(info.get("dependencies") or []) or "none found"
        return (
            f"Project {self.name}. Languages: {', '.join(info.get('languages') or []) or info.get('language') or 'unknown'}. "
            f"Frameworks: {', '.join(info.get('frameworks') or []) or info.get('framework') or 'unknown'}. "
            f"Dependencies: {deps}. Architecture: {info.get('architecture') or 'unknown'}. "
            f"{untrusted_code_note()}"
        )

    def _git_text(self) -> str:
        info = self._safe_git()
        if not info.get("ok"):
            return f"Project {self.name} is not a Git repository, or Git status could not be read. {untrusted_code_note()}"
        history = "; ".join(info.get("history") or []) or "none"
        return (
            f"Git branch {info.get('branch') or 'unknown'}. "
            f"Status: {info.get('status') or 'clean'}. "
            f"Recent commits: {history}. "
            f"Read-only. No commit, push, or change was made. {untrusted_code_note()}"
        )

    def _bugs_text(self) -> str:
        findings = []
        for path in self._walk_files():
            if self.cancelled:
                return spoken_code("cancelled")
            text = self._safe_read(path)
            relative = str(path.relative_to(self.root))
            for pattern, label in _BUG_MARKERS:
                if pattern.search(text):
                    findings.append(f"{relative}: {label}")
                    break
            if len(findings) >= MAX_SEARCH_HITS:
                break
        if not findings:
            return (
                f"No obvious bug markers were found in the scanned files of project {self.name}. "
                f"This is not a proof that the project is correct. Files were not modified. {untrusted_code_note()}"
            )
        return (
            f"Potential issues in project {self.name}: "
            + "; ".join(findings)
            + f". Files were not modified. {untrusted_code_note()}"
        )

    def _summary_text(self) -> str:
        inspect = self._inspect_text()
        git = self._git_text()
        listing = self._list_text(".")
        self.last_summary = f"{inspect} {git} {listing}"
        return (
            f"Summary of project {self.name}. Read-only. {inspect} {git} "
            f"{untrusted_code_note()}"
        )

    def _safe_inspect(self) -> dict:
        languages = {}
        fallback = {}
        files = []
        markup = {"Markdown", "JSON", "HTML", "CSS"}
        for path in self._walk_files():
            files.append(path)
            lang = language_for(path.name)
            if not lang:
                continue
            bucket = fallback if lang in markup else languages
            bucket[lang] = bucket.get(lang, 0) + 1
        chosen = languages or fallback
        language = max(chosen, key=chosen.get) if chosen else ""
        languages = [name for name, _count in sorted(chosen.items(), key=lambda item: (-item[1], item[0]))]
        frameworks = []
        dependencies = []
        names = {path.name for path in files}
        if "package.json" in names:
            frameworks.append("Node")
            dependencies.extend(self._json_deps("package.json"))
            lowered = {item.lower() for item in dependencies}
            if "react" in lowered:
                frameworks.append("React")
            if "electron" in lowered:
                frameworks.append("Electron")
            if "vite" in lowered:
                frameworks.append("Vite")
        if "requirements.txt" in names or "pyproject.toml" in names:
            frameworks.append("Python")
            dependencies.extend(self._text_deps("requirements.txt"))
            lowered = {item.lower() for item in dependencies}
            if "flask" in lowered:
                frameworks.append("Flask")
            if "django" in lowered:
                frameworks.append("Django")
        if "Cargo.toml" in names:
            frameworks.append("Rust")
        architecture = []
        for folder in ("src", "backend", "electron", "tests", "app", "lib"):
            candidate = self.root / folder
            if candidate.is_dir() and not candidate.is_symlink():
                architecture.append(folder)
        return {
            "language": ", ".join(languages) or language,
            "languages": languages,
            "framework": ", ".join(frameworks),
            "frameworks": frameworks,
            "dependencies": dependencies[:12],
            "architecture": ", ".join(architecture) or "flat or mixed layout",
        }

    def _safe_git(self) -> dict:
        git_dir = self.root / ".git"
        if git_dir.is_symlink() or not git_dir.exists():
            return {"ok": False}
        branch = self.git_run(self.root, ["rev-parse", "--abbrev-ref", "HEAD"])
        status = self.git_run(self.root, ["status", "--porcelain=v1", "-b"])
        log = self.git_run(self.root, ["log", "-n", "8", "--pretty=format:%h %s"])
        if branch.get("code") != "ok":
            return {"ok": False}
        history = [line.strip()[:MAX_LINE_CHARS] for line in (log.get("text") or "").splitlines() if line.strip()]
        status_text = (status.get("text") or "").strip() or "clean"
        return {
            "ok": True,
            "branch": (branch.get("text") or "").strip(),
            "status": status_text[:400],
            "history": history,
        }

    def _tree(self, folder: str, limit: int) -> list:
        start = self.root if folder in {"", "."} else self._confine_dir(folder)
        if isinstance(start, str):
            return []
        found = []
        for dirpath, dirnames, filenames in os.walk(start, followlinks=False):
            if self.cancelled:
                break
            current = Path(dirpath)
            if current.is_symlink():
                dirnames[:] = []
                continue
            dirnames[:] = [
                name for name in sorted(dirnames)
                if not skipped_dir(name) and not (current / name).is_symlink()
            ]
            relative_dir = "." if current == self.root else str(current.relative_to(self.root))
            if relative_dir != ".":
                found.append({"kind": "dir", "path": relative_dir})
            for name in sorted(filenames):
                if skipped_dir(name) or blocked_file(name) or (current / name).is_symlink():
                    continue
                relative = name if current == self.root else str((current / name).relative_to(self.root))
                found.append({"kind": "file", "path": relative})
                if len(found) >= limit:
                    return found
            if len(found) >= limit:
                return found
        return found

    def _walk_files(self):
        if self.root is None:
            return
        for dirpath, dirnames, filenames in os.walk(self.root, followlinks=False):
            current = Path(dirpath)
            dirnames[:] = [
                name for name in dirnames
                if not skipped_dir(name) and not (current / name).is_symlink()
            ]
            for name in filenames:
                path = current / name
                if path.is_symlink() or blocked_file(name) or not readable_source(name):
                    continue
                try:
                    confined = confine(self.root, str(path.relative_to(self.root)))
                except PathAccessError:
                    continue
                if confined.is_file() and not confined.is_symlink():
                    yield confined

    def _confine_file(self, relative: str):
        if not relative or blocked_file(relative):
            return spoken_code("blocked" if relative and blocked_file(relative) else "empty")
        try:
            target = confine(self.root, relative)
        except PathAccessError:
            return spoken_code("rejected")
        if target.is_symlink() or not target.is_file():
            return spoken_code("missing")
        if not readable_source(target.name):
            return spoken_code("binary")
        return target

    def _confine_dir(self, relative: str):
        try:
            target = confine(self.root, relative)
        except PathAccessError:
            return spoken_code("rejected")
        if target.is_symlink() or not target.is_dir():
            return spoken_code("missing")
        return target

    def _safe_read(self, path: Path) -> str:
        try:
            data = path.read_bytes()[:MAX_FILE_BYTES]
        except Exception:
            return ""
        if b"\x00" in data:
            return ""
        text = data.decode("utf-8", errors="replace")
        cleaned, _ = redact_secrets(text)
        return cleaned

    def _json_deps(self, name: str) -> list:
        path = self.root / name
        if not path.is_file() or path.is_symlink():
            return []
        text = self._safe_read(path)
        found = []
        for block in re.findall(r'"(?:dev)?[Dd]ependencies"\s*:\s*\{([^}]*)\}', text):
            found.extend(re.findall(r'"([A-Za-z0-9_@./-]+)"\s*:', block))
        return found[:12]

    def _text_deps(self, name: str) -> list:
        path = self.root / name
        if not path.is_file() or path.is_symlink():
            return []
        deps = []
        for line in self._safe_read(path).splitlines():
            cleaned = line.split("#", 1)[0].strip()
            if cleaned:
                deps.append(cleaned.split("==")[0].split(">=")[0].strip())
        return deps[:12]

    def propose(self, files_text: str, folders_text: str = "") -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.write_authorized:
            return spoken_code("write-denied")
        ready = self._ready()
        if ready:
            return ready
        parsed, error = parse_change_request(files_text, folders_text)
        if error:
            return error
        proposal, error = build_proposal(self.root, parsed["files"], parsed["folders"])
        if error:
            self.proposal = None
            self._emit()
            return error
        proposal["workspace"] = self.name
        self.proposal = proposal
        print(
            f"[CODE] propose id={proposal['id']} workspace={self.name} "
            f"files={','.join(item['path'] for item in proposal.get('files') or [])}",
            flush=True,
        )
        self._emit({"command": "preview"})
        self._track_proposal_waiting(proposal.get("files") or [])
        return f"{describe_proposal(proposal)} {untrusted_code_note()}"

    def debug_analyze(self, expected_stdout: str = "") -> str:
        ready = self._ready()
        if ready:
            return ready
        if self.run_preview:
            return "An execution is waiting for approval. Nothing was diagnosed."
        if self.run_output and self.run_output.get("status") == "running":
            return "The program is still running. Nothing was diagnosed."
        self.debug_expected = str(expected_stdout or self.debug_expected or "")
        report = analyze_execution(self.root, self.run_output or {}, self.debug_expected)
        self.debug_report = report
        if (report.get("confirmed") or report.get("suspected")) and self.run_output:
            self.debug_baseline = dict(self.run_output)
            self.repair_attempts = 0
        print(
            f"[DEBUG] analyze run={report.get('run_id') or 'none'} status={report.get('status')} "
            f"confirmed={len(report.get('confirmed') or [])} suspected={len(report.get('suspected') or [])}",
            flush=True,
        )
        self._emit({"command": "debug"})
        return f"{describe_report(report)} {untrusted_code_note()}"

    def debug_repair(self, files_text: str) -> str:
        if not self.write_authorized:
            return spoken_code("write-denied")
        ready = self._ready()
        if ready:
            return ready
        if not self.debug_report or not (self.debug_report.get("confirmed") or self.debug_report.get("suspected")):
            return "There is no confirmed or suspected defect to repair. Analyze a verified execution first."
        if self.repair_attempts >= 1 or (
            self.development_plan and int(self.development_plan.get("repairs") or 0) >= MAX_PLAN_REPAIRS
        ):
            return (
                "A repair was already proposed for this defect. "
                "Stop and report the unresolved issue unless the owner asks for a new analysis."
            )
        parsed, error = parse_change_request(files_text, "")
        if error:
            return error
        for item in parsed.get("files") or []:
            relative = item.get("path") or ""
            before = ""
            try:
                target = confine(self.root, relative)
                if target.is_file() and not target.is_symlink():
                    before = target.read_text(encoding="utf-8")
            except (PathAccessError, OSError):
                return "That repair path is outside the approved project. Nothing was proposed."
            blocked = repair_allowed(relative, before, item.get("content") or "")
            if blocked:
                return blocked
        message = self.propose(files_text, "")
        if self.proposal:
            self.repair_attempts += 1
            if self.debug_report is not None:
                self.debug_report = {
                    **self.debug_report,
                    "proposal_id": self.proposal.get("id") or "",
                    "repair_status": "waiting-approval",
                    "proposed_repair": [
                        {"path": item.get("path") or "", "diff": item.get("diff") or ""}
                        for item in self.proposal.get("files") or []
                    ],
                }
            print(f"[DEBUG] repair proposed id={self.proposal.get('id')}", flush=True)
            if self.development_plan:
                self.development_plan = {
                    **self.development_plan,
                    "repairs": int(self.development_plan.get("repairs") or 0) + 1,
                }
            self._emit({"command": "debug"})
        return message

    def debug_verify(self, expected_stdout: str = "") -> str:
        ready = self._ready()
        if ready:
            return ready
        expected = str(expected_stdout or self.debug_expected or "")
        if expected:
            self.debug_expected = expected
        result = verify_repair(self.debug_baseline or {}, self.run_output or {}, expected)
        if self.debug_report is None:
            self.debug_report = {}
        status = result.get("status") or "unresolved"
        if (
            not result.get("ok")
            and self.debug_report.get("repair_status") == "applied-unverified"
            and (self.run_output or {}).get("id") == (self.debug_baseline or {}).get("id")
        ):
            status = "applied-unverified"
        self.debug_report = {
            **self.debug_report,
            "verification": result,
            "repair_status": status,
        }
        print(f"[DEBUG] verify status={result.get('status')}", flush=True)
        self._emit({"command": "debug"})
        if result.get("ok"):
            return result["message"] + " Speak only from this verified comparison."
        return result["message"] + " Stop and report the unresolved issue. Do not start another repair automatically."

    def test_inspect_project(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        self._refresh_test_inspect()
        self._emit({"command": "test"})
        self._advance_plan("inspect", "completed", "Architecture and test inspection finished.")
        return f"{describe_inspect(self.test_inspect)} {untrusted_code_note()}"

    def test_propose(self, files_text: str) -> str:
        if not self.write_authorized:
            return spoken_code("write-denied")
        ready = self._ready()
        if ready:
            return ready
        parsed, error = parse_change_request(files_text, "")
        if error:
            return error
        for item in parsed.get("files") or []:
            relative = item.get("path") or ""
            if not is_test_path(relative):
                return "That path is not a supported test file. Nothing was proposed."
            before = ""
            try:
                target = confine(self.root, relative)
                if target.is_file() and not target.is_symlink():
                    before = target.read_text(encoding="utf-8")
            except (PathAccessError, OSError):
                return "That test path is outside the approved project. Nothing was proposed."
            blocked = repair_allowed(relative, before, item.get("content") or "")
            if blocked:
                return blocked
            after = item.get("content") or ""
            if before and "assert" in before and "assert" not in after:
                return "A test change cannot weaken assertions. Nothing was proposed."
        return self.propose(files_text, "")

    def propose_test_run(self, relative: str) -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.run_authorized:
            return spoken_code("run-denied")
        ready = self._ready()
        if ready:
            return ready
        preview, error = build_test_preview(self.root, relative)
        if error:
            self.run_preview = None
            self._emit()
            return error
        preview["workspace"] = self.name
        self._bind_run_preview(preview)
        self.run_preview = preview
        print(
            f"[TEST] preview id={preview['id']} workspace={self.name} path={preview.get('path')} "
            f"interpreter={preview.get('interpreter')}",
            flush=True,
        )
        self._emit({"command": "run-preview"})
        self._advance_plan("run", "waiting", "Waiting for exact execution approval.")
        return f"{describe_run(preview)} {untrusted_code_note()}"

    def test_status(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        if self.run_preview:
            return "A test run is waiting for approval. Nothing was executed."
        if self.run_output and self.run_output.get("status") == "running":
            return "The tests are still running. Do not claim a result yet."
        if not self.test_report:
            if self.run_output and is_test_path(self.run_output.get("path") or ""):
                self.test_report = parse_test_result(self.run_output)
                self._bind_test_report(self.test_report, self.run_output)
            else:
                return "There is no verified test result yet. Do not invent one."
        self._mark_test_report_stale_if_needed()
        if self.test_report.get("stale"):
            return (
                "The latest test result is stale because the source snapshot changed. "
                "Do not claim that earlier result still matches the current files."
            )
        return explain_failures(self.test_report, self.run_output or {})

    def plan_objective(self, objective: str) -> str:
        ready = self._ready()
        if ready:
            return ready
        plan, error = build_plan(objective)
        if error:
            return error
        self.development_plan = plan
        self.development_report = None
        print(f"[DEV] plan id={plan['id']} tasks={len(plan.get('tasks') or [])}", flush=True)
        self._emit({"command": "plan"})
        return f"{describe_plan(plan)} Next: {next_action(plan)} {untrusted_code_note()}"

    def plan_status(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        if not self.development_plan:
            return "There is no development plan. Do not invent one."
        return f"{describe_plan(self.development_plan)} Next: {next_action(self.development_plan)}"

    def plan_cancel(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        self.cancel()
        self._emit({"command": "plan"})
        return "The development plan was cancelled. Do not continue that objective."

    def plan_report(self) -> str:
        ready = self._ready()
        if ready:
            return ready
        if self.development_plan and self.run_output and self.run_output.get("status") not in {None, "running"}:
            run_status = "completed" if self.run_output.get("status") == "completed" else "failed"
            self._advance_plan("approve-run", run_status, f"Execution finished with status {self.run_output.get('status')}.")
            self._advance_plan("run", run_status, f"Execution finished with status {self.run_output.get('status')}.")
        report = self._refresh_plan_report()
        print(f"[DEV] report status={report.get('status')}", flush=True)
        self._emit({"command": "plan"})
        if report.get("ok"):
            return report["message"] + " Speak only from this verified report."
        return report["message"] + " Do not claim the development objective succeeded."

    def coding_lab_owns_writes(self) -> bool:
        return bool(self.authorized or self.root)

    def resolve_project_file(self, name: str) -> str:
        cleaned = Path(str(name or "")).name
        if not cleaned or self.root is None:
            return cleaned
        direct = self.root / cleaned
        if direct.is_file() and not direct.is_symlink():
            return cleaned
        matches = []
        for path in self._walk_files():
            if path.name == cleaned:
                matches.append(str(path.relative_to(self.root)))
        if len(matches) == 1:
            return matches[0]
        return cleaned

    def propose_python(self, name: str, code: str) -> str:
        if not self.authorized:
            return (
                spoken_code("denied")
                + " The standalone Python writer was not used."
            )
        if not self.write_authorized:
            return (
                spoken_code("write-denied")
                + " The standalone Python writer was not used."
            )
        relative = self.resolve_project_file(name)
        return self.propose(json.dumps([{"path": relative, "content": code}]))

    def approve(self, proposal_id: str, digest: str = "") -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.write_authorized:
            self.proposal = None
            return spoken_code("write-denied")
        ready = self._ready()
        if ready:
            self.proposal = None
            return ready
        if (
            not self.proposal
            or self.proposal.get("id") != str(proposal_id or "")
            or self.proposal.get("digest") != str(digest or "")
        ):
            return "That approval does not match the reviewed change set. Nothing was written."
        ok, message = apply_proposal(self.root, self.proposal, str(proposal_id))
        if ok:
            self.last_write = {
                "id": self.proposal["id"],
                "root": self.proposal["root"],
                "backup": str(code_edit.BACKUP_ROOT / self.proposal["id"]),
                "created_folders": list(self.proposal.get("created_folders") or []),
                "files": [
                    {
                        "path": item["path"],
                        "content": item["content"],
                        "before_hash": item["before_hash"],
                    }
                    for item in self.proposal["files"]
                ],
            }
            self.proposal = None
            if self.debug_report and self.debug_report.get("proposal_id") == str(proposal_id or ""):
                self.debug_report = {
                    **self.debug_report,
                    "repair_status": "applied-unverified",
                }
            files = (self.last_write or {}).get("files") or []
            self._track_approved_write(files)
            self._mark_test_report_stale_if_needed()
            self._refresh_test_inspect()
            self._refresh_plan_report()
        self._emit()
        return message

    def reject(self, proposal_id: str) -> str:
        if self.proposal and self.proposal.get("id") == str(proposal_id or ""):
            rejected_id = self.proposal.get("id")
            self.proposal = None
            if self.debug_report and self.debug_report.get("proposal_id") == rejected_id:
                self.repair_attempts = 0
                self.debug_report = {
                    **self.debug_report,
                    "repair_status": "rejected",
                }
            self._emit()
            return spoken_code("rejected-change")
        return "That rejection does not match the reviewed change set. Nothing was written."

    def undo(self, proposal_id: str = "") -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.write_authorized:
            return spoken_code("write-denied")
        ready = self._ready()
        if ready:
            return ready
        if not self.last_write or (proposal_id and self.last_write.get("id") != str(proposal_id)):
            return "There is no matching change set to undo."
        ok, message = undo_proposal(self.root, self.last_write)
        if ok:
            self.last_write = None
            self._mark_test_report_stale_if_needed()
            self._refresh_test_inspect()
            self._refresh_plan_report()
        self._emit()
        return message

    def propose_run(self, relative: str) -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.run_authorized:
            return spoken_code("run-denied")
        ready = self._ready()
        if ready:
            return ready
        preview, error = build_run_preview(self.root, relative)
        if error:
            self.run_preview = None
            self._emit()
            return error
        preview["workspace"] = self.name
        self._bind_run_preview(preview)
        self.run_preview = preview
        print(
            f"[RUN] preview id={preview['id']} workspace={self.name} path={preview.get('path')} "
            f"interpreter={preview.get('interpreter')}",
            flush=True,
        )
        self._emit({"command": "run-preview"})
        self._advance_plan("run", "waiting", "Waiting for exact execution approval.")
        return f"{describe_run(preview)} {untrusted_code_note()}"

    def propose_site(self, relative: str = "index.html") -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.run_authorized:
            return spoken_code("run-denied")
        ready = self._ready()
        if ready:
            return ready
        preview, error = build_site_preview(self.root, relative or "index.html")
        if error:
            self.run_preview = None
            self._emit()
            return error
        preview["workspace"] = self.name
        self.run_preview = preview
        self._emit({"command": "run-preview"})
        return f"{describe_run(preview)} {untrusted_code_note()}"

    def approve_run(self, run_id: str, digest: str = "") -> str:
        if not self.authorized:
            return spoken_code("denied")
        if not self.run_authorized:
            self.run_preview = None
            return spoken_code("run-denied")
        ready = self._ready()
        if ready:
            self.run_preview = None
            return ready
        if (
            not self.run_preview
            or self.run_preview.get("id") != str(run_id or "")
            or self.run_preview.get("digest") != str(digest or "")
        ):
            return "That approval does not match the reviewed command. Nothing was run."
        if self._run_thread and self._run_thread.is_alive():
            return "A program is already running. Stop it before starting another."
        preview = dict(self.run_preview)
        self._bind_run_preview(preview)
        self.run_preview = None
        self.run_cancelled = False
        self.run_holder = {"process": None}
        self.active_run_id = preview["id"]
        self.run_output = {
            "id": preview["id"],
            "status": "running",
            "message": "The approved program is running.",
            "stdout": "",
            "stderr": "",
            "exit_code": None,
            "duration_ms": 0,
            "process_state": "running",
            "path": preview.get("path") or "",
            "kind": preview.get("kind") or "",
        }
        print(
            f"[RUN] start id={preview['id']} path={preview.get('path')} interpreter={preview.get('interpreter')}",
            flush=True,
        )

        def worker():
            try:
                result = execute_preview(
                    self.root,
                    preview,
                    preview["id"],
                    preview["digest"],
                    cancel_flag=lambda: self.run_cancelled or not self.run_authorized,
                    holder=self.run_holder,
                )
            except Exception as exc:
                result = {
                    "status": "sandbox-refused",
                    "message": "The isolated run failed. Nothing was treated as success.",
                    "stdout": "",
                    "stderr": str(exc),
                    "exit_code": None,
                    "duration_ms": 0,
                    "process_state": "stopped",
                }
            self._finish_run(preview, result)

        self._run_thread = threading.Thread(target=worker, daemon=True, name=f"code-run-{preview['id']}")
        self._run_thread.start()
        self._emit({"command": "run-preview"})
        return "The approved command is running in isolation. Wait for the verified result. Do not claim success yet."

    def wait_run(self, timeout: float = 12) -> dict:
        thread = self._run_thread
        if thread:
            thread.join(timeout)
        return self.run_output or {}

    def reject_run(self, run_id: str) -> str:
        if self.run_preview and self.run_preview.get("id") == str(run_id or ""):
            self.run_preview = None
            self._emit()
            return spoken_code("rejected-run")
        return "That rejection does not match the reviewed command. Nothing was run."

    def stop_run(self) -> str:
        self.run_cancelled = True
        if self.active_run_id or (self._run_thread and self._run_thread.is_alive()):
            print(f"[RUN] stop requested id={self.active_run_id or 'none'}", flush=True)
        stop_process(self.run_holder.get("process"))
        thread = self._run_thread
        if thread and thread.is_alive():
            thread.join(2)
        if self.run_output and self.run_output.get("status") == "running":
            cancelled = {
                **self.run_output,
                "status": "cancelled",
                "message": "The program was cancelled.",
                "process_state": "stopped",
            }
            self._record_run(cancelled)
        self._emit()
        return spoken_code("run-stopped")

    def last_run_report(self) -> str:
        if self.run_preview:
            return (
                f"Execution {self.run_preview.get('id')} for {self.run_preview.get('path')} is waiting for approval. "
                "Nothing was run."
            )
        if self.run_output and self.run_output.get("status") == "running":
            return (
                f"Execution {self.run_output.get('id')} for {self.run_output.get('path')} is still running. "
                "Do not claim a result yet."
            )
        if not self.run_output:
            return "There is no verified execution result yet. Do not invent one."
        stdout = (self.run_output.get("stdout") or "").strip() or "none"
        stderr = (self.run_output.get("stderr") or "").strip() or "none"
        return (
            f"Latest execution {self.run_output.get('id')} of {self.run_output.get('path')} "
            f"finished with status {self.run_output.get('status')}, exit {self.run_output.get('exit_code')}, "
            f"duration {self.run_output.get('duration_ms')} ms. "
            f"Stdout: {stdout} Stderr: {stderr} "
            "Speak only from this verified result."
        )

    def _finish_run(self, preview: dict, result: dict):
        if result.get("srcdoc"):
            self.website_preview = result.get("srcdoc") or ""
            self.website_preview_id = preview["id"]
            print(f"[RUN] website preview ready id={preview['id']} path={preview.get('path')}", flush=True)
        public = {
            "id": preview["id"],
            "path": preview.get("path") or "",
            "kind": preview.get("kind") or "",
            "status": result.get("status") or "refused",
            "message": result.get("message") or "Nothing was run.",
            "stdout": result.get("stdout") or "",
            "stderr": result.get("stderr") or "",
            "exit_code": result.get("exit_code"),
            "duration_ms": result.get("duration_ms") or 0,
            "process_state": result.get("process_state") or "stopped",
            "source_hash": self._run_source_hash(preview.get("path") or ""),
        }
        if self.active_run_id and self.active_run_id != preview["id"]:
            print(f"[RUN] ignored stale finish id={preview['id']} active={self.active_run_id}", flush=True)
            return
        if self.run_output and self.run_output.get("id") == preview["id"] and self.run_output.get("status") not in {None, "running"}:
            print(f"[RUN] kept terminal state id={preview['id']} status={self.run_output.get('status')}", flush=True)
            self.run_holder = {"process": None}
            self._emit()
            return
        self._record_run(public)
        if public.get("kind") == "test" or is_test_path(public.get("path") or ""):
            self.test_report = parse_test_result(public)
            self._bind_test_report(self.test_report, preview)
            print(
                f"[TEST] result id={public['id']} status={self.test_report.get('status')} "
                f"passed={self.test_report.get('passed')} failed={self.test_report.get('failed')}",
                flush=True,
            )
            self._refresh_test_inspect()
        if self.development_plan and public.get("status") not in {None, "running"}:
            run_status = "completed" if public.get("status") == "completed" else "failed"
            self._advance_plan("approve-run", run_status, f"Execution finished with status {public.get('status')}.")
            self._advance_plan("run", run_status, f"Execution finished with status {public.get('status')}.")
            self._refresh_plan_report()
        self._sync_repair_verification()
        self.run_holder = {"process": None}
        print(
            f"[RUN] finished id={preview['id']} status={public['status']} exit={public['exit_code']} "
            f"duration_ms={public['duration_ms']}",
            flush=True,
        )
        self._emit()
        if self.on_run_complete:
            try:
                self.on_run_complete(self.last_run_report())
            except Exception as exc:
                print(f"[RUN] completion notice failed: {exc}", flush=True)

    def _record_run(self, public: dict):
        current = self.run_output or {}
        if current.get("id") == public.get("id") and current.get("status") not in {None, "running"}:
            return
        self.run_output = public
        if not any(item.get("id") == public.get("id") for item in self.run_history):
            self.run_history.append(public)
            self.run_history = self.run_history[-8:]

    def preview_document(self, preview_id: str) -> str:
        if not preview_id or preview_id != self.website_preview_id:
            return ""
        return self.website_preview or ""

    def clear_run_output(self) -> str:
        self.run_output = None
        self.website_preview = ""
        self.website_preview_id = ""
        self._emit()
        return "The execution output was cleared."

    def _clear_debug(self):
        self.debug_report = None
        self.debug_baseline = None
        self.debug_expected = ""
        self.repair_attempts = 0

    def _clear_tests(self):
        self.test_inspect = None
        self.test_report = None

    def _clear_plan(self):
        self.development_plan = None
        self.development_report = None

    def _sync_repair_verification(self):
        if not self.debug_report or self.debug_report.get("repair_status") not in {"applied-unverified", "unresolved"}:
            return
        if not self.run_output or self.run_output.get("status") in {None, "running"}:
            return
        if not self.debug_baseline or self.run_output.get("id") == self.debug_baseline.get("id"):
            return
        result = verify_repair(self.debug_baseline, self.run_output, self.debug_expected)
        self.debug_report = {
            **self.debug_report,
            "verification": result,
            "repair_status": result.get("status") or "unresolved",
        }
        print(f"[DEBUG] auto-verify status={result.get('status')}", flush=True)

    def _advance_plan(self, kind: str, status: str, detail: str = ""):
        if not self.development_plan or self.development_plan.get("status") not in {"active", "incomplete"}:
            return
        self.development_plan = mark_task(self.development_plan, kind, status, detail)

    def _write_groups(self, files: list) -> tuple:
        paths = [item.get("path") or "" for item in files or []]
        has_tests = any(is_test_path(path) for path in paths)
        has_source = any(path and not is_test_path(path) for path in paths)
        return has_source, has_tests

    def _track_proposal_waiting(self, files: list):
        has_source, has_tests = self._write_groups(files)
        if has_source:
            self._advance_plan("propose", "waiting", "Waiting for exact write approval.")
        if has_tests:
            self._advance_plan("tests", "waiting", "Waiting for exact write approval.")

    def _track_approved_write(self, files: list):
        has_source, has_tests = self._write_groups(files)
        if has_source:
            self._advance_plan("approve-write", "completed", "The approved write was verified.")
            self._advance_plan("propose", "completed", "The source proposal was approved and written.")
        if has_tests:
            self._advance_plan("approve-tests", "completed", "The approved write was verified.")
            self._advance_plan("tests", "completed", "The test proposal was approved and written.")

    def _source_snapshot(self) -> dict:
        hashes = {}
        if not self.root:
            return hashes
        for path in self._walk_files() or []:
            try:
                relative = str(path.relative_to(self.root))
                hashes[relative] = file_fingerprint(path)
            except (OSError, ValueError):
                continue
        return hashes

    def _bind_run_preview(self, preview: dict):
        preview["plan_id"] = (self.development_plan or {}).get("id") or ""
        preview["source_snapshot"] = self._source_snapshot()

    def _bind_test_report(self, report: dict, preview: dict):
        snapshot = dict(preview.get("source_snapshot") or {})
        current = self._source_snapshot()
        report["plan_id"] = preview.get("plan_id") or ""
        report["source_snapshot"] = snapshot
        report["snapshot_match"] = current == snapshot
        report["stale"] = current != snapshot

    def _mark_test_report_stale_if_needed(self):
        if not self.test_report:
            return
        stored = self.test_report.get("source_snapshot")
        if stored is None:
            return
        current = self._source_snapshot()
        if stored != current:
            self.test_report = {
                **self.test_report,
                "stale": True,
                "snapshot_match": False,
            }

    def _refresh_test_inspect(self):
        if not self.root or not self.authorized:
            return
        try:
            self.test_inspect = inspect_tests(self.root)
        except Exception:
            return
        print(
            f"[TEST] inspect frameworks={','.join(self.test_inspect.get('frameworks') or []) or 'none'} "
            f"files={len(self.test_inspect.get('test_files') or [])}",
            flush=True,
        )

    def _plan_test_evidence(self) -> dict:
        self._mark_test_report_stale_if_needed()
        report = self.test_report or {}
        plan_id = (self.development_plan or {}).get("id") or ""
        mismatch = bool(plan_id and report and report.get("plan_id") != plan_id)
        stale = bool(report.get("stale"))
        tests_ok = None
        if report and not stale and not mismatch:
            tests_ok = bool(report.get("ok"))
        return {"tests_ok": tests_ok, "tests_stale": stale, "plan_mismatch": mismatch}

    def _refresh_plan_report(self) -> dict:
        tasks = (self.development_plan or {}).get("tasks") or []
        evidence = {
            "write_verified": bool(self.last_write),
            "run_verified": bool(self.run_output and self.run_output.get("status") not in {None, "running"}),
            "run_required": any(item.get("kind") in {"run", "approve-run"} for item in tasks),
            **self._plan_test_evidence(),
        }
        report = final_report(self.development_plan or {}, evidence)
        self.development_report = report
        if report.get("ok") and self.development_plan:
            self.development_plan = mark_task(self.development_plan, "report", "completed", report["message"])
        elif self.development_plan and report.get("status") == "failed":
            self.development_plan = {
                **self.development_plan,
                "status": "failed",
                "message": report.get("message") or "",
            }
        elif self.development_plan and self.development_plan.get("status") in {"incomplete", "completed"}:
            self.development_plan = {
                **self.development_plan,
                "status": "active" if self.development_plan.get("status") != "cancelled" else "cancelled",
                "message": report.get("message") or self.development_plan.get("message") or "",
            }
        return report

    def _run_source_hash(self, relative: str) -> str:
        if not self.root or not relative:
            return ""
        try:
            return file_fingerprint(confine(self.root, relative))
        except PathAccessError:
            return ""

    def _public_debug_report(self):
        report = self.debug_report
        if not report:
            return None
        proposal = self.proposal or {}
        files = proposal.get("files") or []
        return {
            "status": report.get("status") or "",
            "message": report.get("message") or "",
            "run_id": report.get("run_id") or "",
            "path": report.get("path") or "",
            "original_error": report.get("original_error") or "",
            "root_cause": report.get("root_cause") or "",
            "confirmed": list(report.get("confirmed") or []),
            "suspected": list(report.get("suspected") or []),
            "affected": list(report.get("affected") or []),
            "stale": bool(report.get("stale")),
            "repair_status": report.get("repair_status") or "",
            "verification": report.get("verification") or None,
            "proposed_repair": list(report.get("proposed_repair") or [
                {"path": item.get("path") or "", "diff": item.get("diff") or ""}
                for item in files
            ]),
        }

    def _public_run_preview(self):
        if not self.run_preview:
            return None
        return {
            "id": self.run_preview["id"],
            "digest": self.run_preview["digest"],
            "kind": self.run_preview.get("kind") or "",
            "workspace": self.run_preview.get("workspace") or self.name,
            "path": self.run_preview.get("path") or "",
            "interpreter": self.run_preview.get("interpreter") or "",
            "arguments": list(self.run_preview.get("arguments") or []),
            "cwd": "sanitized temporary copy",
            "timeout_s": self.run_preview.get("timeout_s"),
            "output_limit": self.run_preview.get("output_limit"),
            "memory_bytes": self.run_preview.get("memory_bytes"),
            "cpu_s": self.run_preview.get("cpu_s"),
        }

    def _public_proposal(self):
        if not self.proposal:
            return None
        return {
            "id": self.proposal["id"],
            "digest": self.proposal["digest"],
            "workspace": self.proposal.get("workspace") or self.name,
            "folders": list(self.proposal.get("folders") or []),
            "files": [
                {
                    "path": item["path"],
                    "additions": item["additions"],
                    "removals": item["removals"],
                    "diff": item["diff"],
                    "content": item["content"],
                    "existed": item["existed"],
                }
                for item in self.proposal.get("files") or []
            ],
        }

    def _emit(self, extra=None):
        if not self.on_state:
            return
        payload = self.public_state()
        if extra:
            payload.update(extra)
        try:
            self.on_state(payload)
        except Exception as exc:
            print(f"[RUN] state publish failed: {exc}", flush=True)


def default_git_run(root: Path, args: list) -> dict:
    allowed = {
        ("rev-parse", "--abbrev-ref", "HEAD"),
        ("status", "--porcelain=v1", "-b"),
        ("log", "-n", "8", "--pretty=format:%h %s"),
    }
    if tuple(args) not in allowed:
        return {"code": "rejected", "text": ""}
    env = os.environ.copy()
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_PAGER"] = "cat"
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
            env=env,
        )
    except Exception:
        return {"code": "failed", "text": ""}
    if completed.returncode != 0:
        return {"code": "failed", "text": ""}
    return {"code": "ok", "text": completed.stdout or ""}


def _forbidden_root(root: Path) -> bool:
    resolved = root.resolve()
    home = Path.home().resolve()
    if resolved == Path("/") or resolved == home or resolved == home.parent:
        return True
    if resolved.parent == home and resolved.name in BLOCKED_HOME_NAMES:
        return True
    blocked = (
        Path("/System"),
        Path("/Library"),
        Path("/usr"),
        Path("/bin"),
        Path("/sbin"),
        Path("/private"),
        Path("/etc"),
    )
    return any(resolved == item or item in resolved.parents for item in blocked)
