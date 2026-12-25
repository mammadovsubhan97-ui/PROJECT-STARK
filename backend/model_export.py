"""Copy exported CAD and Blender files into Downloads/JARVIS Models.

Internal lab versions stay under projects/lab. Internal Blender files stay
under projects/blender. This module only writes a versioned copy after the
owner has approved the JARVIS Models folder.
"""

import os
import re
from pathlib import Path

from path_guard import PathAccessError, confine, open_nofollow, real_directory

EXPORT_ALIAS = "JARVIS Models"
EXPORT_DIR_NAME = "JARVIS Models"
ALLOWED_SUFFIXES = frozenset({".stl", ".blend"})
_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


class ModelExportError(ValueError):
    """The export copy is not safe or complete."""


def downloads_directory(home) -> Path:
    downloads = Path(home) / "Downloads"
    if downloads.is_symlink() or not downloads.is_dir():
        raise ModelExportError("The Downloads folder is not available.")
    return real_directory(downloads)


def export_folder_path(home) -> Path:
    downloads = downloads_directory(home)
    folder = confine(downloads, EXPORT_DIR_NAME)
    if folder.is_symlink():
        raise ModelExportError("The JARVIS Models folder cannot be a symlink.")
    if folder.exists() and not folder.is_dir():
        raise ModelExportError("JARVIS Models is not a folder.")
    return folder


def create_export_folder(home) -> Path:
    folder = export_folder_path(home)
    if not folder.exists():
        folder.mkdir(parents=False)
    if folder.is_symlink() or not folder.is_dir():
        raise ModelExportError("The JARVIS Models folder could not be created.")
    return real_directory(folder)


def safe_export_name(name: str) -> str:
    raw = str(name or "")
    filename = Path(raw).name
    if filename != raw or "/" in raw or "\\" in raw or not _SAFE_NAME.match(filename):
        raise ModelExportError("Use a short export file name without a folder path.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ModelExportError("Only STL and Blender files can be copied to JARVIS Models.")
    return filename


def next_versioned_name(folder: Path, filename: str) -> str:
    checked = safe_export_name(filename)
    candidate = confine(folder, checked)
    if not candidate.exists():
        return checked
    stem = Path(checked).stem
    suffix = Path(checked).suffix
    index = 2
    while index < 1000:
        versioned = f"{stem}-v{index:03d}{suffix}"
        path = confine(folder, versioned)
        if not path.exists():
            return versioned
        index += 1
    raise ModelExportError("No free export file name is available.")


def trusted_source(path, project_root) -> Path:
    source = Path(path)
    if source.is_symlink() or not source.is_file():
        raise ModelExportError("The internal export file is missing.")
    resolved = source.resolve()
    roots = (
        Path(project_root) / "projects" / "lab",
        Path(project_root) / "projects" / "blender",
    )
    for root in roots:
        if not root.exists():
            continue
        try:
            resolved.relative_to(real_directory(root))
            return resolved
        except (ValueError, PathAccessError):
            continue
    raise ModelExportError("The export source is outside the project model folders.")


def copy_export(source, project_root, home, filename=None) -> dict:
    trusted = trusted_source(source, project_root)
    folder = create_export_folder(home)
    chosen = next_versioned_name(folder, filename or trusted.name)
    destination = confine(folder, chosen)
    if destination.exists() or destination.is_symlink():
        raise ModelExportError("That export file already exists.")
    data = trusted.read_bytes()
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = open_nofollow(destination, flags, 0o644)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    return {
        "name": chosen,
        "folder": EXPORT_ALIAS,
        "bytes": len(data),
    }


def latest_export(home) -> dict | None:
    folder = export_folder_path(home)
    if not folder.exists() or folder.is_symlink() or not folder.is_dir():
        return None
    newest = None
    newest_mtime = -1
    for entry in folder.iterdir():
        if entry.name.startswith(".") or entry.is_symlink() or not entry.is_file():
            continue
        if entry.suffix.lower() not in ALLOWED_SUFFIXES:
            continue
        try:
            confined = confine(folder, entry.name)
        except PathAccessError:
            continue
        mtime = confined.stat().st_mtime
        if mtime >= newest_mtime:
            newest = confined
            newest_mtime = mtime
    if newest is None:
        return None
    return {"name": newest.name, "path": newest, "folder": folder}


def folder_is_approved(store, home) -> bool:
    if store is None:
        return False
    saved = store.path_for(EXPORT_ALIAS)
    if saved is None:
        return False
    try:
        expected = export_folder_path(home)
    except ModelExportError:
        return False
    try:
        return Path(saved).resolve() == expected.resolve()
    except OSError:
        return False
