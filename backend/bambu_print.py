"""P2S print preparation, AMS selection, and job checks.

This module builds validated job descriptions. It does not start a print.
"""

import ftplib
import json
import re
import ssl
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from bambu_studio import PRINTER_MODEL
from bambu_tunnel import TunnelError, upload_emmc

COLOUR_NAMES = {
    "red": "#FF0000",
    "green": "#00AE42",
    "blue": "#0000FF",
    "black": "#000000",
    "white": "#FFFFFF",
    "yellow": "#FFFF00",
    "orange": "#FF8A00",
    "pink": "#FF69B4",
    "brown": "#8B5A2B",
    "grey": "#808080",
    "gray": "#808080",
    "purple": "#800080",
}
_HEX = re.compile(r"^#?[0-9A-Fa-f]{6}$")


class PrintJobError(RuntimeError):
    """The sliced job is not safe to send."""


def slot_label(slot_id) -> str:
    try:
        index = int(slot_id)
    except (TypeError, ValueError):
        return str(slot_id)
    if 0 <= index <= 3:
        return f"A{index + 1}"
    return str(slot_id)


def label_ams_slots(slots: list) -> list:
    labelled = []
    for slot in slots or []:
        item = dict(slot)
        item["label"] = slot_label(item.get("slot"))
        labelled.append(item)
    return labelled


def normalize_colour(value: str | None):
    text = " ".join((value or "").strip().lower().split())
    if not text:
        return None
    if text in COLOUR_NAMES:
        return COLOUR_NAMES[text]
    if _HEX.match(text):
        return "#" + text.lstrip("#").upper()
    return None


def _rgb(colour: str):
    text = (colour or "").lstrip("#")
    if len(text) < 6:
        return None
    try:
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def colours_match(left: str | None, right: str | None) -> bool:
    a = _rgb(left or "")
    b = _rgb(right or "")
    if not a or not b:
        return False
    return sum((x - y) ** 2 for x, y in zip(a, b)) <= 40 ** 2


def _hsv(colour: str | None):
    rgb = _rgb(colour or "")
    if not rgb:
        return None
    red, green, blue = (channel / 255 for channel in rgb)
    high = max(red, green, blue)
    low = min(red, green, blue)
    delta = high - low
    if delta == 0:
        hue = 0
    elif high == red:
        hue = (60 * ((green - blue) / delta) + 360) % 360
    elif high == green:
        hue = (60 * ((blue - red) / delta) + 120) % 360
    else:
        hue = (60 * ((red - green) / delta) + 240) % 360
    saturation = 0 if high == 0 else delta / high
    return hue, saturation, high


def colour_matches_request(slot_colour: str | None, requested: str | None) -> bool:
    text = " ".join((requested or "").strip().lower().split())
    if not text:
        return True
    if text == "gray":
        text = "grey"
    hsv = _hsv(slot_colour)
    if text in COLOUR_NAMES and hsv:
        hue, saturation, value = hsv
        if text == "black":
            return value <= 0.2
        if text == "white":
            return saturation <= 0.18 and value >= 0.8
        if text == "grey":
            return saturation <= 0.2 and 0.2 < value < 0.85
        if text == "brown":
            return 15 <= hue <= 45 and saturation >= 0.25 and value <= 0.8
        if saturation < 0.25:
            return False
        ranges = {
            "red": hue >= 345 or hue <= 15,
            "orange": 16 <= hue <= 40,
            "yellow": 41 <= hue <= 70,
            "green": 71 <= hue <= 165,
            "blue": 190 <= hue <= 255,
            "purple": 256 <= hue <= 290,
            "pink": 291 <= hue <= 344,
        }
        return bool(ranges.get(text))
    return colours_match(slot_colour, normalize_colour(text))


def select_ams_slot(slots: list, material: str, colour: str | None = None) -> dict:
    wanted = " ".join((material or "").split()).upper()
    wanted_colour = normalize_colour(colour)
    candidates = []
    for slot in slots or []:
        if slot.get("empty"):
            continue
        have = str(slot.get("material") or "").upper()
        if wanted and wanted not in have and have not in wanted:
            continue
        if colour and not colour_matches_request(slot.get("color"), colour):
            continue
        candidates.append(slot)
    if not candidates:
        label = wanted or "the requested material"
        if wanted_colour:
            raise PrintJobError(f"No AMS 2 Pro slot has {label} in the requested colour.")
        raise PrintJobError(f"No AMS 2 Pro slot has {label}.")
    candidates.sort(key=lambda item: (-(item.get("remain_percent") or 0), int(item.get("slot") or 0)))
    chosen = dict(candidates[0])
    chosen["label"] = slot_label(chosen.get("slot"))
    return chosen


def read_slice_job(job_dir: Path) -> dict:
    summary_path = job_dir / "summary.json"
    archive = job_dir / "sliced.gcode.3mf"
    if not summary_path.is_file() or not archive.is_file():
        raise PrintJobError("Slice the model before preparing a print.")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    filaments = []
    filament_maps = []
    nozzle = summary.get("nozzle_mm")
    with zipfile.ZipFile(archive) as zf:
        if "Metadata/slice_info.config" not in zf.namelist():
            raise PrintJobError("The sliced file is missing filament information.")
        root = ElementTree.fromstring(zf.read("Metadata/slice_info.config"))
        plate = root.find("plate")
        if plate is None:
            raise PrintJobError("The sliced file has no plate.")
        for meta in plate.findall("metadata"):
            if meta.get("key") == "filament_maps":
                filament_maps = [part for part in (meta.get("value") or "").split() if part]
            if meta.get("key") == "nozzle_diameters" and meta.get("value"):
                nozzle = meta.get("value")
        for filament in plate.findall("filament"):
            filaments.append({
                "id": int(filament.get("id") or 0),
                "type": filament.get("type") or "",
                "color": filament.get("color") or "",
                "tray_info_idx": filament.get("tray_info_idx") or "",
                "used_g": filament.get("used_g"),
            })
        bed_type = summary.get("bed_type") or ""
        if "Metadata/project_settings.config" in zf.namelist():
            try:
                settings = json.loads(zf.read("Metadata/project_settings.config"))
            except json.JSONDecodeError:
                settings = {}
            bed_type = settings.get("curr_bed_type") or bed_type
            colours = settings.get("filament_colour") or []
            if colours and filaments and not filaments[0].get("color"):
                filaments[0]["color"] = colours[0]
        if "Metadata/plate_1.json" in zf.namelist():
            try:
                plate_json = json.loads(zf.read("Metadata/plate_1.json"))
            except json.JSONDecodeError:
                plate_json = {}
            if not bed_type and plate_json.get("bed_type"):
                bed_type = plate_json.get("bed_type")
            plate_colours = plate_json.get("filament_colors") or []
            if plate_colours and filaments:
                filaments[0]["color"] = plate_colours[0] or filaments[0].get("color")
    if not filaments:
        raise PrintJobError("The sliced file does not name a filament.")
    count = len(filament_maps) or max(item["id"] for item in filaments)
    return {
        "summary": summary,
        "archive": archive,
        "filaments": filaments,
        "filament_count": count,
        "filament_colour": (filaments[0].get("color") or summary.get("filament_colour") or ""),
        "bed_type": bed_type or summary.get("bed_type") or "",
        "nozzle_mm": str(nozzle or summary.get("nozzle_mm") or ""),
        "machine": summary.get("machine") or "",
        "material": summary.get("material") or filaments[0]["type"],
        "printer_model": PRINTER_MODEL,
    }


def ams_mapping_for(filament_count: int, slot_index: int) -> list:
    mapping = [-1] * int(filament_count)
    if not mapping:
        raise PrintJobError("The sliced file does not name a filament.")
    mapping[-1] = int(slot_index)
    return mapping


def _hms_parts(item) -> tuple[int | None, int | None]:
    if isinstance(item, dict):
        try:
            attr = int(item.get("attr")) if item.get("attr") is not None else None
        except (TypeError, ValueError):
            attr = None
        try:
            code = int(item.get("code"))
        except (TypeError, ValueError):
            code = None
        return attr, code
    text = str(item or "")
    attr = None
    code_text = text
    if ":" in text:
        attr_text, code_text = text.split(":", 1)
        try:
            attr = int(attr_text)
        except (TypeError, ValueError):
            attr = None
    try:
        return attr, int(code_text)
    except (TypeError, ValueError):
        return attr, None


def _hms_code(item) -> int | None:
    return _hms_parts(item)[1]


def hms_ecode(item) -> str | None:
    attr, code = _hms_parts(item)
    if attr is None or code is None:
        return None
    return f"{(attr >> 16) & 0xFFFF:04X}-{attr & 0xFFFF:04X}-{(code >> 16) & 0xFFFF:04X}-{code & 0xFFFF:04X}"


MQTT_VERIFY_HMS = "0500-0500-0001-0007"
MQTT_VERIFY_MESSAGE = (
    "HMS_0500-0500-0001-0007: MQTT Command verification failed. "
    "The P2S rejected the unsigned print command. "
    "Bambu Studio signs these commands. Third-party LAN control needs Developer Mode, "
    "or the official Bambu Connect app. Developer Mode is a printer security setting "
    "and was not changed."
)
LUBRICATION_HMS = "0501-0400-0003-0002"
LUBRICATION_MESSAGE = (
    "HMS_0501-0400-0003-0002: Threaded rods need lubrication. "
    "This is a maintenance reminder, not an active printer fault."
)
CANCEL_PRINT_ERRORS = {
    50348044,  # 0300-400C Printing was cancelled.
    83886094,  # 0500-400E Printing was cancelled.
}
PRINT_ERROR_TEXT = {
    50348044: "Printing was cancelled.",
    83886094: "Printing was cancelled.",
    117473283: "Failed to pull out the filament from the extruder.",
}


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def describe_print_error(value) -> str:
    code = _as_int(value)
    if code in (None, 0):
        return ""
    text = PRINT_ERROR_TEXT.get(code)
    hex_code = f"{code:08X}"
    label = f"{hex_code[:4]}-{hex_code[4:]}"
    if text:
        return f"{label}: {text}"
    return f"print error {code} ({label})"


def describe_hms(item) -> str:
    ecode = hms_ecode(item)
    if ecode == MQTT_VERIFY_HMS:
        return MQTT_VERIFY_MESSAGE
    if ecode == LUBRICATION_HMS:
        return LUBRICATION_MESSAGE
    if ecode:
        return f"HMS_{ecode}"
    return f"HMS {item}"


def command_verification_failed(snapshot: dict) -> bool:
    for item in snapshot.get("hms") or []:
        if hms_ecode(item) == MQTT_VERIFY_HMS:
            return True
    return False


def hms_is_blocking(item) -> bool:
    code = _hms_code(item)
    if code is None:
        return True
    severity = code >> 16
    return severity in {1, 2}


def is_cancel_code(value) -> bool:
    return _as_int(value) in CANCEL_PRINT_ERRORS


def job_outcome(snapshot: dict, ignore_mqtt_verify: bool = False) -> str:
    """Classify a printer report as cancelled leftover, genuine failure, or live state."""
    state = str((snapshot or {}).get("state") or "").upper()
    if cancelled_job_ready(snapshot or {}, ignore_mqtt_verify=ignore_mqtt_verify):
        return "cancelled"
    if state == "FAILED":
        return "failed"
    return state.lower() or "unknown"


def cancelled_job_ready(snapshot: dict, ignore_mqtt_verify: bool = False) -> bool:
    state = str(snapshot.get("state") or "").upper()
    if state != "FAILED":
        return False
    print_error = _as_int(snapshot.get("print_error")) or 0
    if print_error not in {0, *CANCEL_PRINT_ERRORS}:
        return False
    for item in snapshot.get("hms") or []:
        if ignore_mqtt_verify and hms_ecode(item) == MQTT_VERIFY_HMS:
            continue
        if hms_is_blocking(item):
            return False
    progress = snapshot.get("progress_percent")
    if progress not in (None, 0, "0"):
        return False
    return True


def printer_errors(snapshot: dict, ignore_mqtt_verify: bool = False) -> list:
    errors = []
    print_error = _as_int(snapshot.get("print_error")) or 0
    cancelled = cancelled_job_ready(snapshot, ignore_mqtt_verify=ignore_mqtt_verify)
    if print_error not in (0, *CANCEL_PRINT_ERRORS):
        errors.append(describe_print_error(print_error) or f"print error {print_error}")
    for item in snapshot.get("hms") or []:
        if ignore_mqtt_verify and hms_ecode(item) == MQTT_VERIFY_HMS:
            continue
        if hms_is_blocking(item):
            errors.append(describe_hms(item))
    state = str(snapshot.get("state") or "").upper()
    if state == "FAILED" and not cancelled:
        errors.append("the printer is in a failed state")
    return errors


def nozzles_match(left, right) -> bool:
    try:
        return abs(float(left) - float(right)) < 0.05
    except (TypeError, ValueError):
        return str(left or "") == str(right or "")


def validate_prepared_job(
    job: dict,
    snapshot: dict,
    material: str,
    colour: str | None = None,
    allow_connect_handoff: bool = False,
) -> dict:
    if not snapshot.get("connected"):
        raise PrintJobError("Connect to the P2S before preparing a print.")
    errors = printer_errors(snapshot, ignore_mqtt_verify=allow_connect_handoff)
    if errors:
        raise PrintJobError("The printer has an active error: " + "; ".join(errors) + ".")
    state = str(snapshot.get("state") or "").upper()
    if state not in {"IDLE", "FINISH", "FINISHED"} and not cancelled_job_ready(
        snapshot, ignore_mqtt_verify=allow_connect_handoff
    ):
        raise PrintJobError(f"The printer is {snapshot.get('state') or 'busy'} and cannot accept a new job.")
    machine = str(job.get("machine") or "")
    if "P2S" not in machine:
        raise PrintJobError("The sliced job is not using a P2S printer profile.")
    printer_nozzle = snapshot.get("nozzle_mm")
    job_nozzle = job.get("nozzle_mm")
    if printer_nozzle not in (None, "") and job_nozzle not in (None, "") and not nozzles_match(printer_nozzle, job_nozzle):
        raise PrintJobError(
            f"The sliced job uses a {job_nozzle} mm nozzle, but the printer reports {printer_nozzle} mm."
        )
    slot = select_ams_slot(snapshot.get("ams_slots") or [], material or job.get("material"), colour)
    mapping = ams_mapping_for(job["filament_count"], int(slot.get("slot") or 0))
    return {
        "slot": slot,
        "ams_mapping": mapping,
        "material": material or job.get("material"),
        "colour": colour,
    }


def project_file_command(remote_name: str, ams_mapping: list, subtask_name: str, storage: str = "emmc") -> dict:
    url = f"brtc://emmc/{remote_name}" if storage == "emmc" else f"ftp:///{remote_name}"
    return {
        "print": {
            "sequence_id": "3",
            "command": "project_file",
            "param": "Metadata/plate_1.gcode",
            "project_id": "0",
            "profile_id": "0",
            "task_id": "0",
            "subtask_id": "0",
            "subtask_name": subtask_name,
            "file": remote_name,
            "url": url,
            "md5": "",
            "timelapse": False,
            "bed_type": "auto",
            "bed_leveling": True,
            "flow_cali": True,
            "vibration_cali": True,
            "layer_inspect": True,
            "use_ams": True,
            "ams_mapping": list(ams_mapping),
        }
    }


def job_control_command(action: str) -> dict:
    if action not in {"pause", "resume", "stop"}:
        raise PrintJobError("Unknown printer command.")
    return {"print": {"sequence_id": "4", "command": action, "param": ""}}


class BambuFTPS(ftplib.FTP_TLS):
    def __init__(self, *args, **kwargs):
        self._sock = None
        super().__init__(*args, **kwargs)

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host)
        self._sock = value

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(
                conn,
                server_hostname=self.host,
                session=self.sock.session,
            )
        return conn, size

    def storbinary(self, cmd, fp, blocksize=8192, callback=None, rest=None):
        self.voidcmd("TYPE I")
        with self.transfercmd(cmd, rest) as conn:
            while True:
                buf = fp.read(blocksize)
                if not buf:
                    break
                conn.sendall(buf)
                if callback:
                    callback(buf)
            if isinstance(conn, ssl.SSLSocket):
                try:
                    conn.unwrap()
                except ssl.SSLError:
                    pass
        return self.voidresp()


def describe_upload_error(exc: Exception, sdcard=None) -> str:
    text = " ".join(str(exc).split())
    lowered = text.lower()
    if "553" in text or "could not create file" in lowered:
        if sdcard is False:
            return (
                "The printer refused to create the file (553 Could not create file). "
                "The P2S reports that no USB storage is inserted, and FTPS writes sliced jobs to that USB drive."
            )
        return (
            "The printer refused to create the file (553 Could not create file). "
            "Insert a writable USB drive in the P2S and try again."
        )
    if "550" in text:
        return f"The printer rejected the upload path: {text}"
    if "530" in text or "login" in lowered:
        return f"FTPS authentication failed: {text}"
    if text:
        return f"The printer rejected the upload: {text}"
    return "The printer rejected the upload."


def upload_3mf(
    host: str,
    access_code: str,
    local_path: Path,
    remote_name: str,
    sdcard=None,
    serial: str | None = None,
) -> dict:
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.3mf$", remote_name):
        raise PrintJobError("Use a short 3MF file name.")
    if not local_path.is_file():
        raise PrintJobError("The sliced file is missing.")
    try:
        uploaded = upload_emmc(host, access_code, local_path, remote_name, serial=serial)
        if not uploaded.get("present") and not uploaded.get("listed"):
            raise PrintJobError("The printer did not confirm that the sliced file is on internal storage.")
        return {
            "size": uploaded["size"],
            "storage": "emmc",
            "listed": uploaded.get("listed"),
            "present": uploaded.get("present"),
        }
    except TunnelError as tunnel_exc:
        if sdcard is False:
            raise PrintJobError(
                "The sliced file could not be written to the P2S internal storage. "
                + str(tunnel_exc)
            ) from tunnel_exc
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    client = BambuFTPS(context=context, timeout=30)
    try:
        client.connect(host, 990)
        client.login("bblp", access_code)
        client.prot_p()
        with local_path.open("rb") as handle:
            client.storbinary(f"STOR {remote_name}", handle)
        size = client.size(remote_name)
    except (OSError, ftplib.Error, ssl.SSLError) as exc:
        raise PrintJobError(describe_upload_error(exc, sdcard)) from exc
    finally:
        try:
            client.quit()
        except Exception:
            try:
                client.close()
            except Exception:
                pass
    local_size = local_path.stat().st_size
    if size is None or int(size) != local_size:
        raise PrintJobError("The uploaded file size did not match the sliced file.")
    return {"size": local_size, "storage": "udisk", "listed": {"name": remote_name, "size": local_size}}
