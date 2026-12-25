"""Propose, approve, and undo exact source edits.

This module writes only after the owner approves one reviewed change set.
It does not run code, install packages, delete unrelated files, or change Git.
"""

import hashlib
import json
import os
import uuid
from pathlib import Path

from code_policy import MAX_FILE_BYTES, blocked_file, readable_source, skipped_dir
from memory_db import contains_secret
from path_guard import PathAccessError, confine, open_nofollow

from app_paths import cache_root, resource_dir

APP_ROOT = resource_dir()
PROTECTED_PREFIXES = ("backend/", "electron/", "native/", "blender/")
PROTECTED_FILES = frozenset({
    "src/featureFlags.js",
    "cspPolicy.js",
    "package.json",
    "package-lock.json",
})
MAX_CHANGES = 8
BACKUP_ROOT = cache_root() / "code-backups"


def protected_target(path: Path, root: Path | None = None) -> bool:
    """True when a path is part of the running JARVIS application or its security controls."""
    try:
        app = APP_ROOT.resolve()
        resolved = path.resolve()
    except OSError:
        return True
    if resolved == app or app in resolved.parents:
        return True
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        for name in ("J.A.R.V.I.S.app", "JARVIS.app", "JARVIS Beta.app"):
            installed = folder / name
            if resolved == installed or installed in resolved.parents:
                return True
    resources = Path(os.environ.get("JARVIS_RESOURCE_DIR") or "")
    if resources.parts and (resolved == resources or resources in resolved.parents):
        return True
    if root is not None:
        try:
            project = Path(root).resolve()
        except OSError:
            return True
        if project == app or app in project.parents:
            return True
    try:
        relative = resolved.relative_to(app)
    except ValueError:
        return False
    text = relative.as_posix()
    if text in PROTECTED_FILES:
        return True
    return any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in PROTECTED_PREFIXES)


def proposal_digest(files: list, folders: list) -> str:
    payload = {
        "files": [{"path": item["path"], "content": item["content"]} for item in files],
        "folders": list(folders),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def file_fingerprint(path: Path) -> str:
    if path.is_symlink():
        return "unavailable"
    if not path.exists():
        return "missing"
    if not path.is_file():
        return "unavailable"
    return hashlib.sha256(_read_bytes_nofollow(path)).hexdigest()


def unified_counts(before: str, after: str) -> tuple:
    import difflib
    diff = list(difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile="before",
        tofile="after",
        lineterm="",
    ))
    additions = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    removals = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))
    return "\n".join(diff), additions, removals


def parse_change_request(files_text: str, folders_text: str) -> tuple:
    try:
        files = json.loads(files_text) if str(files_text or "").strip() else []
        folders = json.loads(folders_text) if str(folders_text or "").strip() else []
    except json.JSONDecodeError:
        return None, "The proposed changes were not valid. Nothing was written."
    if not isinstance(files, list) or not isinstance(folders, list):
        return None, "The proposed changes were not valid. Nothing was written."
    if not files and not folders:
        return None, "Ask for a source change to propose. Nothing was written."
    if len(files) + len(folders) > MAX_CHANGES:
        return None, "That change set is too large. Propose fewer files. Nothing was written."
    return {"files": files, "folders": folders}, ""


def build_proposal(root: Path, files: list, folders: list) -> tuple:
    prepared = []
    prepared_folders = []
    seen = set()
    for raw in folders:
        relative = str(raw or "").strip()
        if not _folder_allowed(relative) or relative in seen:
            return None, "A proposed folder is not allowed. Nothing was written."
        seen.add(relative)
        try:
            target = confine(root, relative)
        except PathAccessError:
            return None, "A proposed folder leaves the approved project. Nothing was written."
        if protected_target(target, root):
            return None, "JARVIS cannot modify its own application or security controls. Nothing was written."
        prepared_folders.append(relative)
    for raw in files:
        if not isinstance(raw, dict):
            return None, "A proposed file is not allowed. Nothing was written."
        relative = str(raw.get("path") or "").strip()
        content = raw.get("content")
        if not isinstance(content, str) or "\x00" in content or len(content.encode("utf-8")) > MAX_FILE_BYTES:
            return None, "A proposed file is empty, too large, or not text. Nothing was written."
        if contains_secret(content) or not readable_source(relative) or blocked_file(relative):
            return None, "A proposed file is private or not a source file. Nothing was written."
        if relative in seen:
            return None, "That change set names the same file twice. Nothing was written."
        seen.add(relative)
        try:
            target = confine(root, relative)
        except PathAccessError:
            return None, "A proposed file leaves the approved project. Nothing was written."
        if protected_target(target, root):
            return None, "JARVIS cannot modify its own application or security controls. Nothing was written."
        if target.is_symlink():
            return None, "A proposed file is a symlink. Nothing was written."
        if target.exists() and not target.is_file():
            return None, "A proposed path is not a source file. Nothing was written."
        parent_parts = Path(relative).parts[:-1]
        if any(skipped_dir(part) for part in parent_parts):
            return None, "A proposed file is inside a skipped directory. Nothing was written."
        before = ""
        if target.is_file():
            data = _read_bytes_nofollow(target)
            if b"\x00" in data or len(data) > MAX_FILE_BYTES:
                return None, "An existing file is too large or not text. Nothing was written."
            before = data.decode("utf-8", errors="replace")
        diff, additions, removals = unified_counts(before, content)
        prepared.append({
            "path": relative,
            "content": content,
            "before_hash": file_fingerprint(target),
            "existed": target.is_file(),
            "additions": additions,
            "removals": removals,
            "diff": diff,
        })
    proposal = {
        "id": uuid.uuid4().hex[:12],
        "root": str(root),
        "files": prepared,
        "folders": prepared_folders,
        "digest": proposal_digest(
            [{"path": item["path"], "content": item["content"]} for item in prepared],
            prepared_folders,
        ),
    }
    return proposal, ""


def describe_proposal(proposal: dict) -> str:
    names = [item["path"] for item in proposal.get("files") or []]
    names.extend(f"{folder}/" for folder in proposal.get("folders") or [])
    workspace = proposal.get("workspace") or "the active coding project"
    return (
        f"Change set {proposal['id']} for workspace {workspace} is waiting for approval. "
        f"Files: {', '.join(names) or 'none'}. "
        "Nothing was written. The owner must approve this exact preview. "
        "Do not say a file was created or modified."
    )


def apply_proposal(root: Path, proposal: dict, approved_id: str) -> tuple:
    if not proposal or proposal.get("id") != approved_id or proposal.get("root") != str(root):
        return False, "That approval does not match the reviewed change set. Nothing was written."
    expected = proposal_digest(
        [{"path": item["path"], "content": item["content"]} for item in proposal.get("files") or []],
        list(proposal.get("folders") or []),
    )
    if expected != proposal.get("digest"):
        return False, "The reviewed change set was altered. Nothing was written."
    targets = []
    for item in proposal.get("files") or []:
        try:
            target = confine(root, item["path"])
        except PathAccessError:
            return False, "A file left the approved project. Nothing was written."
        if protected_target(target, root) or target.is_symlink() or blocked_file(item["path"]):
            return False, "A file is protected. Nothing was written."
        if not readable_source(item["path"]) or contains_secret(item.get("content") or ""):
            return False, "A file is private or not a source file. Nothing was written."
        parent_parts = Path(item["path"]).parts[:-1]
        if any(skipped_dir(part) for part in parent_parts):
            return False, "A file is inside a skipped directory. Nothing was written."
        if file_fingerprint(target) != item["before_hash"]:
            return False, "A file changed after the preview. Nothing was written."
        targets.append((item, target))
    folder_targets = []
    for folder in proposal.get("folders") or []:
        try:
            target = confine(root, folder)
        except PathAccessError:
            return False, "A folder left the approved project. Nothing was written."
        if protected_target(target, root):
            return False, "A folder is protected. Nothing was written."
        folder_targets.append((folder, target))
    backup = _backup_proposal(proposal["id"], targets)
    written = []
    created = []
    created_folders = []
    try:
        for folder, target in folder_targets:
            if target.exists() and not target.is_dir():
                raise OSError(folder)
            if target.is_symlink():
                raise OSError(folder)
            existed = target.exists()
            target.mkdir(parents=True, exist_ok=True)
            if not existed:
                created_folders.append(folder)
        for item, target in targets:
            _write_verified(target, item["content"])
            if file_fingerprint(target) != hashlib.sha256(item["content"].encode("utf-8")).hexdigest():
                raise OSError(item["path"])
            written.append(item["path"])
            if item["before_hash"] == "missing":
                created.append(target)
    except Exception:
        _restore_backup(backup, root)
        for target in created:
            if target.is_file() and not target.is_symlink():
                try:
                    os.remove(target)
                except OSError:
                    pass
        for folder in reversed(created_folders):
            try:
                target = confine(root, folder)
                if target.is_dir() and not target.is_symlink() and not any(target.iterdir()):
                    target.rmdir()
            except (OSError, PathAccessError):
                pass
        return False, "The change set could not be verified. Previous contents were restored."
    proposal["created_folders"] = created_folders
    return True, (
        f"Change set {proposal['id']} was written and verified. "
        f"Files: {', '.join(written) or 'folders only'}. "
        "The code was not run."
    )


def undo_proposal(root: Path, record: dict) -> tuple:
    if not record or record.get("root") != str(root):
        return False, "There is no matching change set to undo."
    backup_dir = Path(record["backup"])
    for item in record.get("files") or []:
        try:
            target = confine(root, item["path"])
        except PathAccessError:
            return False, "Undo stopped because a path left the project. Nothing else was changed."
        current = file_fingerprint(target)
        expected = hashlib.sha256(item["content"].encode("utf-8")).hexdigest()
        if current != expected:
            return False, "A file changed after it was written. Undo did not overwrite it."
    for item in record.get("files") or []:
        target = confine(root, item["path"])
        saved = backup_dir / item["path"]
        if item["before_hash"] == "missing":
            if target.is_file() and not target.is_symlink():
                os.remove(target)
            continue
        data = saved.read_bytes()
        _write_verified(target, data.decode("utf-8"))
        if file_fingerprint(target) != item["before_hash"]:
            return False, "Undo could not restore the original file."
    for folder in reversed(record.get("created_folders") or []):
        try:
            target = confine(root, folder)
        except PathAccessError:
            return False, "Undo stopped because a path left the project. Nothing else was changed."
        if target.is_dir() and not target.is_symlink() and not any(target.iterdir()):
            target.rmdir()
    return True, f"Change set {record['id']} was undone. The code was not run."


def _folder_allowed(relative: str) -> bool:
    if not relative or relative.startswith("/") or "\\" in relative or "\x00" in relative:
        return False
    parts = Path(relative).parts
    return bool(parts) and ".." not in parts and not any(skipped_dir(part) for part in parts)


def _read_bytes_nofollow(path: Path) -> bytes:
    fd = open_nofollow(path, os.O_RDONLY)
    try:
        chunks = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _write_verified(path: Path, text: str):
    data = text.encode("utf-8")
    temporary = path.with_name(f".{path.name}.jarvis-write")
    if temporary.exists() or temporary.is_symlink() or path.is_symlink():
        raise OSError("unsafe write target")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = open_nofollow(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(temporary, path)
    if path.read_bytes() != data:
        raise OSError("verified contents did not match")


def _backup_proposal(proposal_id: str, targets: list) -> Path:
    backup = BACKUP_ROOT / proposal_id
    backup.mkdir(parents=True, exist_ok=True)
    for item, target in targets:
        if item["before_hash"] == "missing":
            continue
        destination = backup / item["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(_read_bytes_nofollow(target))
    return backup


def _restore_backup(backup: Path, root: Path):
    if not backup.exists():
        return
    for path in backup.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        relative = str(path.relative_to(backup))
        try:
            target = confine(root, relative)
        except PathAccessError:
            continue
        _write_verified(target, path.read_text(encoding="utf-8"))
