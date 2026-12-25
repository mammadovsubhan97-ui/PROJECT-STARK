"""Save approved Python files in the persistent coding workspace.

The workspace is projects/python under the application root. It is not the
temporary project, so a restart does not delete generated files. This module
writes a file. It does not open Thonny and it does not run code.
"""

import os
import re
from pathlib import Path

from memory_db import contains_secret
from path_guard import PathAccessError, confine, open_nofollow, real_directory

WORKSPACE_NAME = "python"
MAX_CODE_CHARS = 12000
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}\.py$")

WRITE_PYTHON_TOOL = {
    "name": "write_python_file",
    "description": (
        "Saves one complete standalone Python program after the owner approves the full code, "
        "then opens that file in Thonny. Use this only when no Coding Lab project is active. "
        "If a Coding Lab project is active, call code_propose instead. "
        "Pass a short file name ending in .py and the complete code. "
        "Do not pass a filesystem path. Do not run the program. "
        "If he asks you to type the code into Thonny instead, use enter_text or aim_pointer."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "name": {"type": "STRING", "description": "A short file name such as circle_area.py."},
            "code": {"type": "STRING", "description": "The complete Python program, exactly as he should approve it."},
        },
        "required": ["name", "code"],
    },
}


def workspace_root(project_root: str | Path) -> Path:
    root = Path(project_root) / "projects" / WORKSPACE_NAME
    root.mkdir(parents=True, exist_ok=True)
    return real_directory(root)


def safe_python_name(name: str) -> str:
    cleaned = Path(str(name or "").strip()).name
    if cleaned != str(name or "").strip() or not _NAME.fullmatch(cleaned):
        raise ValueError("The Python file name is not allowed.")
    if cleaned.startswith("."):
        raise ValueError("The Python file name is not allowed.")
    return cleaned


def checked_code(code: str) -> str:
    if not isinstance(code, str) or not code.strip():
        raise ValueError("The Python program is empty.")
    if "\x00" in code or len(code) > MAX_CODE_CHARS:
        raise ValueError("The Python program is not allowed.")
    if contains_secret(code):
        raise ValueError("The Python program contains a secret.")
    return code


def allocate_name(root: Path, name: str) -> str:
    chosen = safe_python_name(name)
    stem = chosen[:-3]
    candidate = chosen
    index = 2
    while True:
        target = confine(root, candidate)
        if not target.exists():
            return candidate
        candidate = f"{stem}_{index}.py"
        safe_python_name(candidate)
        index += 1
        if index > 1000:
            raise ValueError("No unused Python file name is available.")


def save_python(root: Path, name: str, code: str) -> Path:
    filename = safe_python_name(name)
    text = checked_code(code)
    target = confine(root, filename)
    if target.exists() or target.is_symlink():
        raise PathAccessError("That Python file already exists.")
    fd = open_nofollow(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    return target
