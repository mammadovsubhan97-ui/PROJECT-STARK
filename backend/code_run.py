"""Controlled execution of approved workspace programs.

Execution uses macOS sandbox-exec. A working directory or argument filter is
not treated as a sandbox. If that OS isolation is unavailable, execution is
refused. This module does not install packages, open a shell, or change Git.
"""

import base64
import hashlib
import json
import mimetypes
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import time
import uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

from code_edit import file_fingerprint, protected_target
from code_policy import MAX_FILE_BYTES, blocked_file, readable_source, skipped_dir
from code_test import is_test_path
from memory_db import contains_secret, redact_secrets
from path_guard import PathAccessError, confine, real_directory

SANDBOX_EXEC = Path("/usr/bin/sandbox-exec")
RUN_ROOT = Path.home() / "Library" / "Caches" / "PROJECT-STARK" / "code-runs"
DEFAULT_TIMEOUT_S = 8
MAX_TIMEOUT_S = 20
MAX_OUTPUT_CHARS = 20000
MAX_CPU_S = 8
MAX_MEMORY_BYTES = 256 * 1024 * 1024
MAX_OPEN_FILES = 32
MAX_PROCESSES = 16
PYTHON_CANDIDATES = (
    "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3",
    "/opt/homebrew/bin/python3",
    "/usr/bin/python3",
)
NODE_CANDIDATES = (
    "/usr/local/bin/node",
    "/opt/homebrew/bin/node",
    "/usr/bin/node",
)
RUNNABLE_SUFFIXES = {".py", ".js", ".mjs", ".cjs"}
SITE_SUFFIXES = {".html", ".htm", ".css", ".js"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
REMOTE_SCHEMES = {"http", "https", "file", "javascript", "data"}


_SANDBOX_READY = None


def sandbox_available() -> bool:
    global _SANDBOX_READY
    if _SANDBOX_READY is not None:
        return _SANDBOX_READY
    if not SANDBOX_EXEC.is_file() or not os.access(SANDBOX_EXEC, os.X_OK):
        _SANDBOX_READY = False
        return False
    python = find_python()
    if not python:
        _SANDBOX_READY = False
        return False
    probe_root = Path(os.path.realpath(RUN_ROOT / "probe"))
    try:
        if probe_root.exists():
            shutil.rmtree(probe_root, ignore_errors=True)
        probe_root.mkdir(parents=True)
        profile = probe_root / "sandbox.sb"
        profile.write_text(_sandbox_profile(probe_root), encoding="utf-8")
        completed = subprocess.run(
            [str(SANDBOX_EXEC), "-f", str(profile), python, "-I", "-c", "print('sandbox-ok')"],
            cwd=str(probe_root),
            env=_clean_env(probe_root),
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        _SANDBOX_READY = completed.returncode == 0 and "sandbox-ok" in (completed.stdout or "")
    except Exception:
        _SANDBOX_READY = False
    finally:
        shutil.rmtree(probe_root, ignore_errors=True)
    return _SANDBOX_READY


def find_python() -> str:
    for candidate in PYTHON_CANDIDATES:
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.resolve())
    return ""


def find_node() -> str:
    for candidate in NODE_CANDIDATES:
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.resolve())
    return ""


def command_digest(preview: dict) -> str:
    payload = {
        "interpreter": preview.get("interpreter") or "",
        "arguments": list(preview.get("arguments") or []),
        "path": preview.get("path") or "",
        "cwd": preview.get("cwd") or "",
        "source_hash": preview.get("source_hash") or "",
        "timeout_s": preview.get("timeout_s"),
        "kind": preview.get("kind") or "",
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_run_preview(root: Path, relative: str, timeout_s: int = DEFAULT_TIMEOUT_S) -> tuple:
    if not sandbox_available():
        return None, "Genuine OS isolation is unavailable. Nothing was run."
    relative = str(relative or "").strip()
    if not relative or any(char in relative for char in ";&|`$<>\n"):
        return None, "That execution request is not allowed. Nothing was run."
    try:
        target = confine(root, relative)
    except PathAccessError:
        return None, "That file leaves the approved project. Nothing was run."
    if protected_target(target, root) or target.is_symlink() or blocked_file(relative):
        return None, "That file is protected or private. Nothing was run."
    if not target.is_file():
        return None, "That file was not found in the active project. Nothing was run."
    suffix = target.suffix.lower()
    if suffix in {".html", ".htm"}:
        return build_site_preview(root, relative)
    if suffix not in RUNNABLE_SUFFIXES or not readable_source(target.name):
        return None, "Only Python and JavaScript programs can be run. Nothing was run."
    data = target.read_bytes()
    if b"\x00" in data or len(data) > MAX_FILE_BYTES:
        return None, "That file is too large or not text. Nothing was run."
    text = data.decode("utf-8", errors="replace")
    if contains_secret(text):
        return None, "That file contains a secret. Nothing was run."
    if suffix == ".py":
        interpreter = find_python()
        arguments = ["-s", "-E", relative]
    else:
        interpreter = find_node()
        arguments = [relative]
    if not interpreter:
        return None, "The required interpreter is not available. Nothing was run."
    timeout = max(1, min(int(timeout_s or DEFAULT_TIMEOUT_S), MAX_TIMEOUT_S))
    preview = {
        "id": uuid.uuid4().hex[:12],
        "kind": "program",
        "root": str(root),
        "workspace": root.name,
        "path": relative,
        "interpreter": interpreter,
        "arguments": arguments,
        "cwd": "",
        "source_hash": hashlib.sha256(data).hexdigest(),
        "timeout_s": timeout,
        "output_limit": MAX_OUTPUT_CHARS,
        "memory_bytes": MAX_MEMORY_BYTES,
        "cpu_s": MAX_CPU_S,
    }
    preview["digest"] = command_digest(preview)
    return preview, ""


def build_test_preview(root: Path, relative: str, timeout_s: int = DEFAULT_TIMEOUT_S) -> tuple:
    preview, error = build_run_preview(root, relative, timeout_s=timeout_s)
    if error or not preview:
        return preview, error
    if preview.get("kind") != "program" or not is_test_path(preview.get("path") or ""):
        return None, "That file is not a supported unittest or node:test file. Nothing was run."
    path = preview["path"]
    if path.endswith(".py"):
        preview["arguments"] = ["-s", "-E", "-m", "unittest", path]
    else:
        preview["arguments"] = ["--test", path]
    preview["kind"] = "test"
    preview["digest"] = command_digest(preview)
    return preview, ""


def build_site_preview(root: Path, relative: str = "index.html") -> tuple:
    relative = str(relative or "index.html").strip() or "index.html"
    try:
        target = confine(root, relative)
    except PathAccessError:
        return None, "That file leaves the approved project. Nothing was previewed."
    if protected_target(target, root) or not target.is_file() or target.is_symlink():
        return None, "That website file is not available. Nothing was previewed."
    html = _read_site_file(target)
    if html is None:
        return None, "That website file is private or unreadable. Nothing was previewed."
    srcdoc = _assemble_site(root, target, html)
    if not srcdoc:
        return None, "That website could not be assembled. Nothing was previewed."
    preview = {
        "id": uuid.uuid4().hex[:12],
        "kind": "website",
        "root": str(root),
        "workspace": root.name,
        "path": relative,
        "interpreter": "isolated-preview",
        "arguments": [relative],
        "cwd": "",
        "source_hash": hashlib.sha256(srcdoc.encode("utf-8")).hexdigest(),
        "timeout_s": 0,
        "output_limit": MAX_OUTPUT_CHARS,
        "memory_bytes": 0,
        "cpu_s": 0,
        "srcdoc": srcdoc,
    }
    preview["digest"] = command_digest(preview)
    return preview, ""


def describe_run(preview: dict) -> str:
    args = " ".join(preview.get("arguments") or [])
    return (
        f"Execution {preview['id']} for workspace {preview.get('workspace') or 'project'} is waiting for approval. "
        f"Interpreter: {preview.get('interpreter')}. Arguments: {args}. "
        f"File: {preview.get('path')}. Working directory: a sanitized temporary copy. "
        f"Timeout: {preview.get('timeout_s')} seconds. Output limit: {preview.get('output_limit')} characters. "
        "Nothing was run. The owner must approve this exact command and source snapshot. "
        "Do not say the program ran."
    )


def execute_preview(root: Path, preview: dict, approved_id: str, approved_digest: str, cancel_flag=None, holder=None) -> dict:
    result = {
        "ok": False,
        "status": "refused",
        "stdout": "",
        "stderr": "",
        "exit_code": None,
        "duration_ms": 0,
        "process_state": "not-started",
        "message": "Nothing was run.",
    }
    if not preview or preview.get("id") != approved_id or preview.get("digest") != approved_digest:
        result["message"] = "That approval does not match the reviewed command. Nothing was run."
        return result
    if preview.get("root") != str(root) or command_digest(preview) != preview.get("digest"):
        result["message"] = "The reviewed command was altered. Nothing was run."
        return result
    if not sandbox_available():
        result["status"] = "sandbox-unavailable"
        result["message"] = "Genuine OS isolation is unavailable. Nothing was run."
        return result
    try:
        target = confine(root, preview["path"])
    except PathAccessError:
        result["message"] = "That file leaves the approved project. Nothing was run."
        return result
    if file_fingerprint(target) != preview.get("source_hash") and preview.get("kind") in {"program", "test"}:
        result["status"] = "stale"
        result["message"] = "The source file changed after the preview. Nothing was run."
        return result
    if preview.get("kind") == "website":
        rebuilt, error = build_site_preview(root, preview["path"])
        if error or not rebuilt or rebuilt.get("source_hash") != preview.get("source_hash"):
            result["status"] = "stale"
            result["message"] = "The website files changed after the preview. Nothing was previewed."
            return result
        result.update({
            "ok": True,
            "status": "completed",
            "process_state": "previewed",
            "stdout": "The isolated website preview is ready.",
            "message": "The isolated website preview is ready. No browser profile or network access was used.",
            "srcdoc": preview.get("srcdoc") or rebuilt.get("srcdoc") or "",
        })
        return result
    workspace = None
    started = time.monotonic()
    process = None
    try:
        workspace = _prepare_workspace(root, preview["id"])
        preview = dict(preview)
        preview["cwd"] = str(workspace)
        profile = workspace / "sandbox.sb"
        profile.write_text(_sandbox_profile(workspace), encoding="utf-8")
        env = _clean_env(workspace)
        argv = [str(SANDBOX_EXEC), "-f", str(profile), preview["interpreter"], *preview["arguments"]]
        process = subprocess.Popen(
            argv,
            cwd=str(workspace),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            preexec_fn=_apply_limits,
        )
        if holder is not None:
            holder["process"] = process
        result["process_state"] = "running"
        deadline = time.monotonic() + float(preview["timeout_s"])
        while True:
            if cancel_flag and cancel_flag():
                _kill_tree(process)
                stdout, stderr = process.communicate(timeout=2)
                result.update(_finished(stdout, stderr, process.returncode, started, "cancelled", "The program was cancelled."))
                return result
            if time.monotonic() >= deadline:
                _kill_tree(process)
                stdout, stderr = process.communicate(timeout=2)
                result.update(_finished(stdout, stderr, process.returncode, started, "timeout", "The program timed out."))
                return result
            if process.poll() is not None:
                stdout, stderr = process.communicate(timeout=2)
                status = "completed" if process.returncode == 0 else "program-error"
                message = (
                    "The program finished successfully."
                    if process.returncode == 0
                    else "The program exited with an error."
                )
                result.update(_finished(stdout, stderr, process.returncode, started, status, message))
                result["ok"] = process.returncode == 0
                return result
            time.sleep(0.05)
    except Exception:
        if process is not None:
            _kill_tree(process)
        result["status"] = "sandbox-refused"
        result["process_state"] = "stopped"
        result["message"] = "The isolated run failed. Nothing was treated as success."
        result["duration_ms"] = int((time.monotonic() - started) * 1000)
        return result
    finally:
        if workspace and workspace.exists():
            shutil.rmtree(workspace, ignore_errors=True)


def stop_process(process) -> None:
    if process is not None:
        _kill_tree(process)


def _finished(stdout, stderr, code, started, status, message) -> dict:
    out = _clip(_clean_output(stdout))
    err = _clip(_clean_output(stderr))
    return {
        "stdout": out,
        "stderr": err,
        "exit_code": code,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "process_state": "stopped",
        "status": status,
        "message": message,
        "ok": status == "completed",
    }


def _prepare_workspace(root: Path, run_id: str) -> Path:
    RUN_ROOT.mkdir(parents=True, exist_ok=True)
    workspace = Path(os.path.realpath(RUN_ROOT / run_id))
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    source = real_directory(root)
    for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = [
            name for name in dirnames
            if not skipped_dir(name) and not (current / name).is_symlink()
        ]
        relative_dir = current.relative_to(source)
        destination_dir = workspace / relative_dir
        destination_dir.mkdir(parents=True, exist_ok=True)
        for name in filenames:
            path = current / name
            relative = str((relative_dir / name).as_posix()) if str(relative_dir) != "." else name
            if path.is_symlink() or blocked_file(relative) or not readable_source(name):
                continue
            try:
                confined = confine(source, relative)
            except PathAccessError:
                continue
            data = confined.read_bytes()
            if b"\x00" in data or len(data) > MAX_FILE_BYTES:
                continue
            text = data.decode("utf-8", errors="replace")
            if contains_secret(text):
                continue
            (workspace / relative).write_bytes(data)
    return workspace


def _sandbox_profile(workspace: Path) -> str:
    real = str(Path(os.path.realpath(workspace)))
    if any(char in real for char in '"\n'):
        raise OSError("unsafe workspace")
    reads = [
        "/usr",
        "/System",
        "/Library",
        "/opt",
        "/private/var/db",
        "/private/etc",
        "/dev",
        "/Applications",
        real,
    ]
    read_rules = " ".join(f'(subpath "{item}")' for item in reads)
    return "\n".join([
        "(version 1)",
        "(deny default)",
        "(allow process*)",
        "(allow sysctl-read)",
        "(allow mach-lookup)",
        "(allow file-read-metadata)",
        f'(allow file-read* {read_rules} (literal "/"))',
        f'(allow file-write* (subpath "{real}"))',
        "(deny network*)",
        "",
    ])


def _clean_env(workspace: Path) -> dict:
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(workspace),
        "TMPDIR": str(workspace),
        "LANG": "C",
        "LC_ALL": "C",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def _apply_limits():
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_CPU_S, MAX_CPU_S))
    resource.setrlimit(resource.RLIMIT_NOFILE, (MAX_OPEN_FILES, MAX_OPEN_FILES))
    # RLIMIT_NPROC is per-user on macOS, so it is not a safe per-run bound here.
    if sys.platform != "darwin":
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (MAX_PROCESSES, MAX_PROCESSES))
        except (ValueError, OSError):
            pass
    try:
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY_BYTES, MAX_MEMORY_BYTES))
    except (ValueError, OSError):
        pass


def _kill_tree(process):
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        try:
            process.kill()
        except OSError:
            pass


def _clean_output(data) -> str:
    if data is None:
        return ""
    text = data.decode("utf-8", errors="replace") if isinstance(data, (bytes, bytearray)) else str(data)
    cleaned, _ = redact_secrets(text)
    return cleaned


def _clip(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return text[:MAX_OUTPUT_CHARS] + "\n[output truncated]"


def _read_site_file(path: Path):
    if path.is_symlink() or not path.is_file() or blocked_file(path.name):
        return None
    data = path.read_bytes()
    if b"\x00" in data or len(data) > MAX_FILE_BYTES:
        return None
    text = data.decode("utf-8", errors="replace")
    if contains_secret(text):
        return None
    return text


def _read_nearby(root: Path, folder: Path, name: str) -> str:
    candidate = folder / name
    try:
        relative = str(candidate.relative_to(root))
        confined = confine(root, relative)
    except (ValueError, PathAccessError):
        return ""
    return _read_site_file(confined) or ""


def _assemble_site(root: Path, target: Path, html: str) -> str:
    parser = _SiteParser()
    parser.feed(html)
    parser.close()
    folder = target.parent
    styles = []
    scripts = []
    seen_css = set()
    seen_js = set()
    for href in parser.stylesheets:
        text = _read_site_asset(root, folder, href)
        if text and href not in seen_css:
            styles.append(_inline_css_urls(root, folder, text))
            seen_css.add(href)
    nearby_css = _read_nearby(root, folder, "style.css")
    if nearby_css and "style.css" not in seen_css:
        styles.append(_inline_css_urls(root, folder, nearby_css))
    styles.extend(parser.inline_styles)
    for src in parser.scripts:
        text = _read_site_asset(root, folder, src)
        if text and src not in seen_js:
            scripts.append(text)
            seen_js.add(src)
    nearby_js = _read_nearby(root, folder, "script.js")
    if nearby_js and "script.js" not in seen_js:
        scripts.append(nearby_js)
    scripts.extend(parser.inline_scripts)
    body = _rewrite_local_images(root, folder, "".join(parser.body) or html)
    return _isolated_document(body, styles, scripts)


def _isolated_document(body: str, styles: list, scripts: list) -> str:
    css = "\n".join(_escape_style(item) for item in styles if item)
    js = "\n".join(_escape_script(item) for item in scripts if item)
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">"
        "<meta http-equiv=\"Content-Security-Policy\" content=\""
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;\">"
        f"<style>{css}</style></head><body>{body}"
        f"<script>{js}</script></body></html>"
    )


def _escape_style(css: str) -> str:
    return re.sub(r"</style", r"<\\/style", css or "", flags=re.I)


def _escape_script(js: str) -> str:
    return re.sub(r"</script", r"<\\/script", js or "", flags=re.I)


def _is_remote_url(url: str) -> bool:
    raw = str(url or "").strip()
    if not raw or raw.startswith("#") or raw.startswith("//"):
        return True
    return urlparse(raw).scheme.lower() in REMOTE_SCHEMES


def _site_relative(root: Path, folder: Path, url: str) -> str:
    raw = unquote(str(url or "").split("?")[0].split("#")[0]).strip()
    if not raw or _is_remote_url(raw) or Path(raw).is_absolute():
        return ""
    try:
        relative = os.path.relpath((folder / raw), root)
    except ValueError:
        return ""
    if relative.startswith(".."):
        return ""
    return relative


def _read_site_asset(root: Path, folder: Path, url: str) -> str:
    relative = _site_relative(root, folder, url)
    if not relative:
        return ""
    try:
        confined = confine(root, relative)
    except PathAccessError:
        return ""
    if confined.suffix.lower() not in {".css", ".js"}:
        return ""
    return _read_site_file(confined) or ""


def _image_data_url(root: Path, folder: Path, url: str) -> str:
    relative = _site_relative(root, folder, url)
    if not relative:
        return ""
    try:
        confined = confine(root, relative)
    except PathAccessError:
        return ""
    if confined.suffix.lower() not in IMAGE_SUFFIXES or confined.is_symlink() or not confined.is_file():
        return ""
    data = confined.read_bytes()
    if b"\x00" in data or len(data) > MAX_FILE_BYTES:
        return ""
    mime = mimetypes.guess_type(confined.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _inline_css_urls(root: Path, folder: Path, css: str) -> str:
    def replace(match):
        quote = match.group(1) or ""
        data = _image_data_url(root, folder, match.group(2).strip())
        if not data:
            return "url()"
        return f"url({quote}{data}{quote})"

    return re.sub(r"url\((['\"]?)(.*?)\1\)", replace, css or "")


def _rewrite_local_images(root: Path, folder: Path, html: str) -> str:
    def replace(match):
        prefix, quote, url = match.group(1), match.group(2), match.group(3)
        data = _image_data_url(root, folder, url)
        if not data:
            return f"{prefix}{quote}{quote}"
        return f"{prefix}{quote}{data}{quote}"

    return re.sub(r"(<img\b[^>]*?\bsrc\s*=\s*)(['\"])(.*?)\2", replace, html or "", flags=re.I)


class _SiteParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.body = []
        self.stylesheets = []
        self.scripts = []
        self.inline_styles = []
        self.inline_scripts = []
        self._in_head = False
        self._in_body = False
        self._in_style = False
        self._in_script = False
        self._skip_script_src = False
        self._style = []
        self._script = []
        self._seen_body = False

    def handle_starttag(self, tag, attrs):
        attributes = {key: value or "" for key, value in attrs}
        if tag == "html":
            return
        if tag == "head":
            self._in_head = True
            return
        if tag == "body":
            self._in_body = True
            self._seen_body = True
            return
        if tag == "link" and "stylesheet" in attributes.get("rel", "").lower():
            href = attributes.get("href", "")
            if href:
                self.stylesheets.append(href)
            return
        if tag == "style":
            self._in_style = True
            self._style = []
            return
        if tag == "script":
            src = attributes.get("src", "")
            if src:
                self.scripts.append(src)
                self._skip_script_src = True
            else:
                self._in_script = True
                self._script = []
            return
        if tag in {"meta", "title", "link"}:
            return
        if self._capture_body():
            self.body.append(self.get_starttag_text() or "")

    def handle_endtag(self, tag):
        if tag == "head":
            self._in_head = False
            return
        if tag == "body":
            self._in_body = False
            return
        if tag == "style" and self._in_style:
            self._in_style = False
            self.inline_styles.append("".join(self._style))
            return
        if tag == "script":
            if self._skip_script_src:
                self._skip_script_src = False
                return
            if self._in_script:
                self._in_script = False
                self.inline_scripts.append("".join(self._script))
            return
        if tag in {"html", "head"}:
            return
        if self._capture_body():
            self.body.append(f"</{tag}>")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in {"img", "br", "hr", "meta", "link", "input"}:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self._in_script:
            self._script.append(data)
            return
        if self._in_style:
            self._style.append(data)
            return
        if self._in_head:
            return
        if self._capture_body():
            self.body.append(data)

    def handle_entityref(self, name):
        if self._capture_body() and not self._in_head:
            self.body.append(f"&{name};")

    def handle_charref(self, name):
        if self._capture_body() and not self._in_head:
            self.body.append(f"&#{name};")

    def _capture_body(self) -> bool:
        return self._in_body or not self._seen_body
