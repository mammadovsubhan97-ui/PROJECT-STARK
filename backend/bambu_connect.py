"""Official Bambu Connect handoff for authorized P2S print control.

JARVIS imports a sliced file through the documented bambu-connect://import-file
scheme. Connect still requires its own Send step before a print starts. Pause,
resume, and stop stay in the Connect window. This module does not publish MQTT
print commands and does not change printer security settings.
"""

from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree
import plistlib
import re
import subprocess
import threading
import time
import uuid
import zipfile

from path_guard import PathAccessError, confine, real_directory

CONNECT_APP = Path("/Applications/Bambu Connect.app")
CONNECT_SCHEME = "bambu-connect"
CONNECT_VERSION = "1.0.0"
CONNECT_BUNDLE_ID = "com.bambulab.bambu-connect"
HANDOFF_DIR = Path.home() / "Library" / "Caches" / "PROJECT-STARK" / "bambu-connect"
MODEL_SETTINGS = "Metadata/model_settings.config"
_LAUNCH_LOCK = threading.Lock()
_LAUNCHED = {}
_LAUNCH_WINDOW_S = 2.0
_META_VALUE = re.compile(r'^(?P<pre>\s*<metadata\b[^>]*\bvalue=")(?P<val>.*)(?P<post>"\s*/>\s*)$')
_SAFE_HANDOFF_NAME = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


class BambuConnectError(RuntimeError):
    """Bambu Connect is missing or the handoff path is not allowed."""


def connect_status() -> dict:
    installed = CONNECT_APP.is_dir() and not CONNECT_APP.is_symlink()
    version = None
    bundle_id = None
    if installed:
        info = CONNECT_APP / "Contents" / "Info.plist"
        try:
            payload = plistlib.loads(info.read_bytes())
            version = payload.get("CFBundleShortVersionString")
            bundle_id = payload.get("CFBundleIdentifier")
        except (OSError, plistlib.InvalidFileException, ValueError):
            version = None
    return {
        "installed": installed and bundle_id == CONNECT_BUNDLE_ID,
        "version": version,
        "bundle_id": bundle_id,
        "scheme": CONNECT_SCHEME,
    }


def confined_job_archive(project_root, archive) -> Path:
    jobs = real_directory(Path(project_root) / "projects" / "print" / "jobs")
    try:
        path = confine(jobs, str(Path(archive).resolve()))
    except PathAccessError as exc:
        raise BambuConnectError("The sliced file is outside the print job folder.") from exc
    if path.is_symlink() or not path.is_file():
        raise BambuConnectError("The sliced file is missing.")
    if path.name != "sliced.gcode.3mf" and not path.name.endswith(".gcode.3mf"):
        raise BambuConnectError("Bambu Connect needs a sliced .gcode.3mf file.")
    return path


def connect_display_name(name: str, archive: Path) -> str:
    label = Path(str(name or "").strip() or archive.name).name
    if not label or any(ch in label for ch in "\0\n\r"):
        raise BambuConnectError("The print name is not allowed.")
    lower = label.lower()
    if lower.endswith(".gcode.3mf") or lower.endswith(".3mf"):
        return label
    stem = label
    if lower.endswith(".stl"):
        stem = label[:-4]
    stem = stem.strip(" .") or archive.parent.name or "JARVIS"
    return f"{stem}.gcode.3mf"


def repair_model_settings_xml(xml: str) -> str:
    """Escape Bambu CLI quotes so Connect can parse model_settings.config."""
    lines = []
    for line in xml.splitlines(keepends=True):
        ending = ""
        body = line
        if body.endswith("\r\n"):
            ending = "\r\n"
            body = body[:-2]
        elif body.endswith("\n"):
            ending = "\n"
            body = body[:-1]
        match = _META_VALUE.match(body)
        if match and '"' in match.group("val"):
            escaped = match.group("val").replace('"', "&quot;")
            body = f'{match.group("pre")}{escaped}{match.group("post")}'
        lines.append(body + ending)
    return "".join(lines)


def handoff_directory() -> Path:
    folder = Path(HANDOFF_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        folder.chmod(0o700)
    except OSError:
        pass
    return folder.resolve()


def _handoff_filename(source: Path) -> str:
    job = source.parent.name
    if _SAFE_HANDOFF_NAME.match(job):
        return f"{job}.gcode.3mf"
    return "sliced.gcode.3mf"


def _write_zip_entry(archive: zipfile.ZipFile, info: zipfile.ZipInfo, data: bytes) -> None:
    copied = zipfile.ZipInfo(filename=info.filename, date_time=info.date_time)
    copied.compress_type = info.compress_type
    copied.external_attr = info.external_attr
    archive.writestr(copied, data)


def prepare_connect_archive(source: Path) -> Path:
    """Copy a confined sliced archive to a Connect-readable handoff file.

    Bambu Studio CLI writes unescaped quotes in model_settings.config. Connect
    parses that file with a strict XML reader and leaves the import dialog open
    when the parse throws. The project also lives on the Desktop, which makes
    Connect ask for Desktop-folder access. The handoff copy stays in Caches.
    """
    source = Path(source)
    dest = handoff_directory() / _handoff_filename(source)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        if zipfile.is_zipfile(source):
            with zipfile.ZipFile(source, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    if info.filename == MODEL_SETTINGS:
                        repaired = repair_model_settings_xml(data.decode("utf-8"))
                        try:
                            ElementTree.fromstring(repaired)
                        except ElementTree.ParseError as exc:
                            raise BambuConnectError(
                                "The sliced file settings could not be prepared for Bambu Connect."
                            ) from exc
                        data = repaired.encode("utf-8")
                    _write_zip_entry(zout, info, data)
        else:
            tmp.write_bytes(source.read_bytes())
        tmp.replace(dest)
        dest.chmod(0o600)
    except BambuConnectError:
        if tmp.exists():
            tmp.unlink()
        raise
    except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
        if tmp.exists():
            tmp.unlink()
        raise BambuConnectError("The sliced file could not be prepared for Bambu Connect.") from exc
    return dest


def import_file_url(archive: Path, name: str) -> str:
    label = connect_display_name(name, Path(archive))
    return (
        f"{CONNECT_SCHEME}://import-file"
        f"?path={quote(str(archive), safe='')}"
        f"&name={quote(label, safe='')}"
        f"&version={CONNECT_VERSION}"
    )


def import_handoff(project_root, archive, name: str) -> dict:
    status = connect_status()
    if not status["installed"]:
        raise BambuConnectError("Bambu Connect is not installed.")
    source = confined_job_archive(project_root, archive)
    path = prepare_connect_archive(source)
    label = connect_display_name(name or source.parent.name, source)
    return {
        "id": uuid.uuid4().hex,
        "kind": "import",
        "path": str(path),
        "name": label,
        "url": import_file_url(path, label),
        "started": False,
    }


def open_handoff() -> dict:
    status = connect_status()
    if not status["installed"]:
        raise BambuConnectError("Bambu Connect is not installed.")
    return {"id": uuid.uuid4().hex, "kind": "open", "started": False}


def _launch_key(handoff: dict) -> str:
    if handoff.get("kind") == "import":
        return f"import:{handoff.get('url') or ''}"
    return f"open:{handoff.get('command') or 'connect'}"


def launch_handoff(handoff: dict) -> dict:
    if not handoff:
        raise BambuConnectError("Bambu Connect was not opened.")
    key = _launch_key(handoff)
    now = time.monotonic()
    with _LAUNCH_LOCK:
        last = _LAUNCHED.get(key)
        if last is not None and now - last < _LAUNCH_WINDOW_S:
            handoff["opened"] = True
            handoff["duplicate"] = True
            return handoff
        try:
            if handoff.get("kind") == "import":
                subprocess.run(["/usr/bin/open", handoff["url"]], check=True, timeout=10)
            else:
                subprocess.run(["/usr/bin/open", "-a", str(CONNECT_APP)], check=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as exc:
            raise BambuConnectError("Bambu Connect could not be opened.") from exc
        _LAUNCHED[key] = time.monotonic()
    handoff["opened"] = True
    handoff["duplicate"] = False
    return handoff
