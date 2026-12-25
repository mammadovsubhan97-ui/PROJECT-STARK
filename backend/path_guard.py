"""Confine file access to a real directory and reject traversal or symlink escapes."""

import os
from pathlib import Path


class PathAccessError(PermissionError):
    """Raised when a path leaves an approved directory or uses a symlink."""


def real_directory(root) -> Path:
    root_path = Path(root)
    if root_path.is_symlink():
        raise PathAccessError("Approved directory must not be a symlink")
    resolved = root_path.resolve()
    if resolved.is_symlink():
        raise PathAccessError("Approved directory must not be a symlink")
    return resolved


def confine(root, user_path: str) -> Path:
    """Return a path that is lexically and physically inside root.

    Missing files are allowed so callers can create them. Existing symlinks
    anywhere in the relative path are rejected, including links that point
    back inside the directory.
    """
    if not isinstance(user_path, str) or user_path == "":
        raise PathAccessError("Path is required")
    if "\x00" in user_path:
        raise PathAccessError("Invalid path")

    root_resolved = real_directory(root)
    candidate = Path(user_path)
    if not candidate.is_absolute():
        candidate = root_resolved / candidate

    normalized = Path(os.path.normpath(str(candidate)))
    try:
        normalized.relative_to(root_resolved)
    except ValueError as exc:
        raise PathAccessError("Path escapes the approved directory") from exc

    try:
        relative = candidate.resolve(strict=False).relative_to(root_resolved)
    except ValueError as exc:
        raise PathAccessError("Path escapes the approved directory") from exc

    current = root_resolved
    parts = relative.parts
    for index, part in enumerate(parts):
        if part in ("", ".", ".."):
            raise PathAccessError("Invalid path component")
        current = current / part
        if current.is_symlink():
            raise PathAccessError("Symlinks are not allowed")
        is_last = index == len(parts) - 1
        if current.exists() and not is_last and not current.is_dir():
            raise PathAccessError("Not a directory")

    if current.is_symlink():
        raise PathAccessError("Symlinks are not allowed")
    try:
        current.resolve(strict=False).relative_to(root_resolved)
    except ValueError as exc:
        raise PathAccessError("Path escapes the approved directory") from exc
    return current


def open_nofollow(path: Path, flags: int, mode: int = 0o644) -> int:
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if os.O_CREAT & flags:
        return os.open(path, flags, mode)
    return os.open(path, flags)


def list_directory(path: Path) -> list:
    names = []
    with os.scandir(path) as entries:
        for entry in entries:
            if entry.is_symlink():
                continue
            names.append(entry.name)
    names.sort()
    return names
