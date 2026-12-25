"""Print preparation, monitoring, and held start for the Bambu Lab P2S.

The first supervised print stays blocked until the owner explicitly approves it.
"""

import json
import os
import time
from pathlib import Path

from bambu_connect import BambuConnectError, connect_status, import_handoff, launch_handoff, open_handoff
from bambu_lan import BambuLanClient, spoken_printer_status
from bambu_print import (
    MQTT_VERIFY_MESSAGE,
    PrintJobError,
    colour_matches_request,
    colours_match,
    cancelled_job_ready,
    command_verification_failed,
    describe_hms,
    describe_print_error,
    is_cancel_code,
    job_outcome,
    label_ams_slots,
    read_slice_job,
    upload_3mf,
    validate_prepared_job,
)
from bambu_studio import (
    DEFAULT_BED_TYPE,
    DEFAULT_MATERIAL,
    DEFAULT_NOZZLE,
    BambuStudioError,
    resolve_bed_type,
    slice_stl,
    studio_status,
)
from path_guard import PathAccessError, confine, open_nofollow, real_directory
from printer_credentials import (
    CredentialError,
    load_credentials,
    public_credentials,
    save_credentials,
)

PHYSICAL_PRINTER_COMMANDS = True
PHYSICAL_PRINT_START = True
_STOPS = (
    "stop using the printer",
    "stop printer control",
    "revoke print",
    "turn off print",
)
_EMERGENCY = (
    "emergency stop",
    "stop the print",
    "cancel the print",
    "abort the print",
)


def is_print_stop(text: str) -> bool:
    plain = " ".join((text or "").lower().replace("'", "").split())
    return any(phrase in plain for phrase in _STOPS)


def is_print_emergency(text: str) -> bool:
    plain = " ".join((text or "").lower().replace("'", "").split())
    return any(phrase in plain for phrase in _EMERGENCY)


def print_root(project_root) -> Path:
    root = Path(project_root) / "projects" / "print"
    root.mkdir(parents=True, exist_ok=True)
    (root / "imports").mkdir(parents=True, exist_ok=True)
    (root / "jobs").mkdir(parents=True, exist_ok=True)
    return real_directory(root)


class PrintAgent:
    def __init__(self, project_root=None, home=None, open_connect=True):
        self.project_root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        self.home = Path(home) if home else Path.home()
        self.enabled = False
        self.last_error = None
        self.last_slice = None
        self.connect_approved = False
        self.start_approved = False
        self.prepared = None
        self.lan = BambuLanClient()
        from app_paths import credentials_dir
        self.backend_dir = credentials_dir()
        self.transport = None
        self.connect_handoff = None
        self.open_connect = open_connect
        self._restore_last_slice()

    def grant(self):
        self.enabled = True
        self.last_error = None

    def revoke(self):
        self.enabled = False
        self.start_approved = False
        self.prepared = None
        self.disconnect_printer()

    def detect_studio(self):
        return studio_status()

    def _allowed_sources(self):
        roots = [
            self.project_root / "projects" / "lab" / "exports",
            self.project_root / "projects" / "blender" / "exports",
        ]
        downloads = self.home / "Downloads" / "JARVIS Models"
        if downloads.is_dir() and not downloads.is_symlink():
            roots.append(downloads)
        return roots

    def resolve_stl(self, name: str) -> Path:
        filename = Path(str(name or "")).name
        if filename != str(name or "") or not filename.lower().endswith(".stl"):
            raise BambuStudioError("Use a short STL file name.")
        for root in self._allowed_sources():
            if not root.exists() or root.is_symlink():
                continue
            try:
                candidate = confine(root, filename)
            except PathAccessError:
                continue
            if candidate.is_file() and not candidate.is_symlink():
                return candidate
        raise BambuStudioError("That STL was not found in the Engineering Lab, Blender exports, or JARVIS Models.")

    def import_stl(self, name: str) -> Path:
        source = self.resolve_stl(name)
        folder = print_root(self.project_root) / "imports"
        destination = confine(folder, source.name)
        if destination.exists():
            stem = destination.stem
            index = 2
            while True:
                destination = confine(folder, f"{stem}-v{index:03d}.stl")
                if not destination.exists():
                    break
                index += 1
        data = source.read_bytes()
        fd = open_nofollow(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        return destination

    def slice_model(
        self,
        name: str = "StarkCube.stl",
        nozzle: str = DEFAULT_NOZZLE,
        material: str = DEFAULT_MATERIAL,
        colour: str | None = None,
        bed_type: str | None = None,
    ):
        self.last_error = None
        if not self.enabled:
            self.last_error = "Print control is off. Enable PRINT first."
            return None
        try:
            imported = self.import_stl(name)
            return self._slice_imported(imported, name, nozzle, material, colour, bed_type)
        except (BambuStudioError, PathAccessError, OSError) as exc:
            self.last_error = str(exc)
            return None

    def _slice_imported(self, imported: Path, source_name: str, nozzle: str, material: str, colour: str | None, bed_type: str | None):
        job = print_root(self.project_root) / "jobs" / imported.stem
        if job.exists():
            index = 2
            while True:
                candidate = print_root(self.project_root) / "jobs" / f"{imported.stem}-v{index:03d}"
                if not candidate.exists():
                    job = candidate
                    break
                index += 1
        result = slice_stl(
            imported,
            job,
            nozzle=nozzle,
            material=material,
            colour=colour,
            bed_type=bed_type or resolve_bed_type(),
        )
        result["source"] = source_name
        result["imported"] = imported.name
        result["job"] = job.name
        self.last_slice = result
        summary = job / "summary.json"
        summary.write_text(json.dumps(result, indent=2), encoding="utf-8")
        return result

    def _slice_matches_prepare(self, job: dict, colour: str | None, slot_colour: str | None, bed_type: str) -> bool:
        sliced_bed = str(job.get("bed_type") or self.last_slice.get("bed_type") or "")
        if sliced_bed != bed_type:
            return False
        sliced_colour = job.get("filament_colour") or self.last_slice.get("filament_colour")
        wanted = slot_colour or colour
        if not wanted:
            return True
        if colour and not colour_matches_request(sliced_colour, colour) and not colours_match(sliced_colour, wanted):
            return False
        return colours_match(sliced_colour, slot_colour) if slot_colour else True

    def credentials_public(self) -> dict:
        return public_credentials(load_credentials(self.backend_dir))

    def save_printer_credentials(self, host: str, serial: str, access_code: str) -> dict:
        if not self.enabled:
            raise CredentialError("Print control is off. Enable PRINT first.")
        if not str(access_code or "").strip():
            existing = load_credentials(self.backend_dir)
            if existing:
                access_code = existing["access_code"]
        saved = save_credentials(host, serial, access_code, self.backend_dir)
        creds = load_credentials(self.backend_dir)
        if creds:
            self.lan.configure(creds["host"], creds["serial"], creds["access_code"])
        return saved

    def approve_connect(self):
        self.connect_approved = True

    def approve_start(self):
        self.start_approved = True

    def connect_printer(self):
        self.last_error = None
        if not self.enabled:
            self.last_error = "Print control is off. Enable PRINT first."
            return False
        if not self.connect_approved:
            self.last_error = "Printer connection needs approval first."
            return False
        creds = load_credentials(self.backend_dir)
        if not creds:
            self.last_error = "Save the printer IP, serial number, and LAN access code first."
            return False
        self.lan.configure(creds["host"], creds["serial"], creds["access_code"])
        try:
            self.lan.start()
            return True
        except Exception as exc:
            self.last_error = str(exc)
            return False

    def disconnect_printer(self):
        self.connect_approved = False
        self.start_approved = False
        self.lan.stop()

    def _snapshot(self) -> dict:
        if self.transport is not None:
            return self.transport.snapshot()
        return self.lan.snapshot()

    def refresh_status(self, timeout: float = 2.5) -> dict:
        if self.transport is not None:
            return self.transport.snapshot()
        before = self.lan.last_update
        self.lan.request_status()
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.lan.last_update and self.lan.last_update != before:
                break
            time.sleep(0.05)
        return self.lan.snapshot()

    def prepare_print(self, material: str = DEFAULT_MATERIAL, colour: str | None = None, slot: str | None = None):
        self.last_error = None
        self.start_approved = False
        if not self.enabled:
            self.last_error = "Print control is off. Enable PRINT first."
            return None
        self._restore_last_slice()
        if not self.last_slice or not self.last_slice.get("job"):
            self.last_error = "Slice the model before preparing a print."
            return None
        try:
            job_dir = print_root(self.project_root) / "jobs" / self.last_slice["job"]
            job = read_slice_job(job_dir)
            checked = validate_prepared_job(
                job,
                self.refresh_status(),
                material or self.last_slice.get("material"),
                colour,
                allow_connect_handoff=True,
            )
            wanted_slot = str(slot or "").strip().upper()
            chosen_slot = checked.get("slot") or {}
            chosen = str(chosen_slot.get("label") or "").upper()
            if wanted_slot and chosen != wanted_slot:
                raise PrintJobError(f"The selected AMS slot is {chosen or 'unknown'}, not {wanted_slot}.")
            bed_type = resolve_bed_type()
            slot_colour = chosen_slot.get("color")
            if not self._slice_matches_prepare(job, colour, slot_colour, bed_type):
                imported_name = self.last_slice.get("imported")
                imported = None
                if imported_name:
                    candidate = print_root(self.project_root) / "imports" / Path(str(imported_name)).name
                    if candidate.is_file() and not candidate.is_symlink():
                        imported = candidate
                if imported is None:
                    imported = self.import_stl(self.last_slice.get("source") or "StarkCube.stl")
                self._slice_imported(
                    imported,
                    self.last_slice.get("source") or imported.name,
                    self.last_slice.get("nozzle_mm") or DEFAULT_NOZZLE,
                    material or self.last_slice.get("material") or DEFAULT_MATERIAL,
                    slot_colour or colour,
                    bed_type,
                )
                job_dir = print_root(self.project_root) / "jobs" / self.last_slice["job"]
                job = read_slice_job(job_dir)
            remote_name = f"{self.last_slice['job']}.gcode.3mf"
            archive = Path(job["archive"])
            snapshot = self.refresh_status()
            storage = "emmc"
            if self.transport is not None:
                uploaded = self.transport.upload(archive, remote_name)
                if isinstance(uploaded, dict) and uploaded.get("storage"):
                    storage = uploaded["storage"]
            else:
                creds = load_credentials(self.backend_dir)
                if not creds:
                    raise PrintJobError("Save the printer IP, serial number, and LAN access code first.")
                uploaded = upload_3mf(
                    creds["host"],
                    creds["access_code"],
                    archive,
                    remote_name,
                    sdcard=snapshot.get("sdcard"),
                    serial=creds.get("serial"),
                )
                storage = (uploaded or {}).get("storage") or "emmc"
        except (PrintJobError, BambuStudioError, PathAccessError, OSError, json.JSONDecodeError) as exc:
            self.last_error = str(exc)
            self.prepared = None
            return None
        self.prepared = {
            "job": self.last_slice["job"],
            "source": self.last_slice.get("source"),
            "archive": str(job["archive"]),
            "remote_name": remote_name,
            "material": checked["material"],
            "colour": colour,
            "filament_colour": job.get("filament_colour") or slot_colour,
            "bed_type": job.get("bed_type") or bed_type,
            "slot": checked["slot"],
            "ams_mapping": checked["ams_mapping"],
            "machine": job["machine"],
            "nozzle_mm": job["nozzle_mm"],
            "storage": storage,
            "uploaded": True,
        }
        return self.prepared

    def _restore_last_slice(self):
        if self.last_slice:
            return
        jobs = print_root(self.project_root) / "jobs"
        newest = None
        newest_mtime = -1
        for folder in jobs.iterdir():
            summary = folder / "summary.json"
            archive = folder / "sliced.gcode.3mf"
            if not folder.is_dir() or not summary.is_file() or not archive.is_file():
                continue
            mtime = summary.stat().st_mtime
            if mtime >= newest_mtime:
                newest = summary
                newest_mtime = mtime
        if newest is None:
            return
        try:
            loaded = json.loads(newest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if isinstance(loaded, dict) and loaded.get("job"):
            try:
                parsed = read_slice_job(newest.parent)
                loaded["filament_colour"] = parsed.get("filament_colour") or loaded.get("filament_colour")
                loaded["bed_type"] = parsed.get("bed_type") or loaded.get("bed_type")
            except (PrintJobError, OSError, json.JSONDecodeError, KeyError, ValueError):
                pass
            self.last_slice = loaded

    def dashboard(self) -> dict:
        self._restore_last_slice()
        studio = self.detect_studio()
        connect = connect_status()
        live = self._snapshot()
        creds = self.credentials_public()
        nozzle = live.get("nozzle_mm")
        connected = bool(live.get("connected"))
        slots = label_ams_slots(live.get("ams_slots") or []) if connected else []
        reconnecting = bool(live.get("reconnecting")) and not connected
        cancelled = connected and cancelled_job_ready(live, ignore_mqtt_verify=True)
        outcome = job_outcome(live, ignore_mqtt_verify=True) if connected else "offline"
        if reconnecting:
            display_state = "reconnecting"
        elif cancelled:
            display_state = "cancelled"
        elif connected:
            display_state = live.get("state")
        else:
            display_state = "offline"
        fail_reason = live.get("fail_reason") if connected else None
        print_error = live.get("print_error") if connected else None
        if cancelled or is_cancel_code(print_error):
            visible_print_error = None
        else:
            visible_print_error = print_error
        return {
            "studio": studio,
            "bambu_connect": connect,
            "connect_handoff": self.connect_handoff,
            "print_authorized": self.enabled,
            "physical_commands": PHYSICAL_PRINTER_COMMANDS,
            "print_start_held": not PHYSICAL_PRINT_START,
            "credentials_saved": bool(creds.get("saved")),
            "printer_host": creds.get("host"),
            "printer_serial": creds.get("serial"),
            "connect_approved": self.connect_approved,
            "printer_connected": connected,
            "reconnecting": reconnecting,
            "connection_error": live.get("last_error") or self.last_error,
            "state": display_state,
            "raw_state": live.get("state") if connected else ("reconnecting" if reconnecting else "offline"),
            "cancelled_job": cancelled,
            "job_outcome": outcome if connected else display_state,
            "progress_percent": live.get("progress_percent") if connected else None,
            "time_remaining": live.get("time_remaining_min") if connected else None,
            "layer_num": live.get("layer_num") if connected else None,
            "total_layer_num": live.get("total_layer_num") if connected else None,
            "temperatures": live.get("temperatures") if connected else None,
            "ams_slots": slots,
            "ams_note": (
                None if connected and slots
                else "AMS 2 Pro slots stay unavailable until the printer reports them."
            ),
            "nozzle_mm": nozzle if connected else None,
            "print_error": visible_print_error,
            "fail_reason": fail_reason,
            "fail_reason_text": describe_print_error(fail_reason) if connected else "",
            "hms": live.get("hms") if connected else [],
            "hms_text": [describe_hms(item) for item in (live.get("hms") or [])] if connected else [],
            "sdcard": live.get("sdcard") if connected else None,
            "slice": self.last_slice,
            "prepared": None if not self.prepared else {
                "job": self.prepared.get("job"),
                "source": self.prepared.get("source"),
                "material": self.prepared.get("material"),
                "colour": self.prepared.get("colour"),
                "filament_colour": self.prepared.get("filament_colour"),
                "bed_type": self.prepared.get("bed_type"),
                "slot": (self.prepared.get("slot") or {}).get("label"),
                "ams_mapping": self.prepared.get("ams_mapping"),
                "uploaded": self.prepared.get("uploaded"),
                "storage": self.prepared.get("storage"),
            },
            "bed_type": (self.last_slice or {}).get("bed_type") or DEFAULT_BED_TYPE,
            "bed_type_note": (
                "The printer report does not name the installed build plate. "
                f"P2S slicing uses {DEFAULT_BED_TYPE}. Cool Plate is not supported on this printer."
            ),
            "nozzle_note": (
                f"The printer reports a {nozzle} mm nozzle."
                if connected and nozzle
                else "The installed nozzle was not read from the printer. The P2S 0.4 mm profile is used until the printer reports its nozzle."
            ),
            "firmware": live.get("firmware"),
            "printer_model": "P2S",
            "guide": (
                "On the P2S screen, open Settings, then LAN Only, and read the IP address and LAN access code. "
                "The serial number is under Settings, then Device."
            ),
            "note": (
                "START PRINT opens Bambu Connect after the separate final approval. "
                "Opening Connect does not start the print. Send in Bambu Connect starts it. "
                "Pause, resume, and stop open Bambu Connect. "
                "They do not pause, resume, or stop the printer. "
                "Stop the job in Bambu Connect or on the printer screen. "
                + (
                    MQTT_VERIFY_MESSAGE + " "
                    if command_verification_failed(live)
                    else ""
                )
                + (
                    "The previous job was cancelled. The printer is idle and can accept a new job."
                    if cancelled
                    else (
                        "The printer reported a failed job. Prepare stays blocked until that fault clears."
                        if outcome == "failed"
                        else (
                            f"The printer is {live.get('state')}."
                            if connected and live.get("state")
                            else "The supervised calibration print is waiting for your final approval."
                        )
                    )
                )
                + (
                    f" Previous job reason: {describe_print_error(fail_reason)}."
                    if cancelled and describe_print_error(fail_reason)
                    else ""
                )
            ),
        }

    def spoken_status(self) -> str:
        text = spoken_printer_status(self.dashboard())
        dash = self.dashboard()
        if dash.get("layer_num") is not None and dash.get("total_layer_num") is not None:
            if f"Layer {dash.get('layer_num')}" not in text:
                text += f" Layer {dash.get('layer_num')} of {dash.get('total_layer_num')}."
        if dash.get("bed_type"):
            text += f" Slicing uses {dash.get('bed_type')}."
        if dash.get("bed_type_note"):
            text += f" {dash.get('bed_type_note')}"
        if self.prepared:
            slot = (self.prepared.get("slot") or {}).get("label")
            colour = self.prepared.get("filament_colour") or self.prepared.get("colour") or ""
            text += f" Prepared job uses AMS slot {slot}"
            if colour:
                text += f" with filament colour {colour}"
            text += "."
        for item in dash.get("hms_text") or []:
            text += f" {item}"
        if not PHYSICAL_PRINT_START:
            text += " The first supervised print is waiting for your explicit approval."
        else:
            text += " A print starts only after your final confirmation."
        return text

    def _require_ready(self):
        if not self.enabled:
            self.last_error = "Print control is off. Enable PRINT first."
            return False
        if not PHYSICAL_PRINTER_COMMANDS:
            self.last_error = "Physical printer commands are disabled."
            return False
        if not self._snapshot().get("connected") and self.transport is None:
            self.last_error = "The printer is not connected."
            return False
        return True

    def start_print(self, *_args, **_kwargs):
        self.last_error = None
        if not self._require_ready():
            return None
        if not self.prepared:
            self.last_error = "Prepare the sliced job before starting a print."
            return None
        if not self.start_approved:
            self.last_error = "Starting a print needs a separate final approval."
            return None
        if not PHYSICAL_PRINT_START:
            self.last_error = "The first supervised print is waiting for your explicit approval. A print was not started."
            self.start_approved = False
            return None
        if not self.prepared.get("uploaded"):
            self.last_error = "The sliced file has not been uploaded to the printer."
            self.start_approved = False
            return None
        try:
            snapshot = self._snapshot()
            validate_prepared_job(
                {
                    "machine": self.prepared.get("machine"),
                    "nozzle_mm": self.prepared.get("nozzle_mm"),
                    "material": self.prepared.get("material"),
                    "filament_count": len(self.prepared.get("ams_mapping") or []),
                },
                snapshot,
                self.prepared.get("material"),
                self.prepared.get("colour"),
                allow_connect_handoff=True,
            )
            handoff = import_handoff(
                self.project_root,
                self.prepared["archive"],
                self.prepared.get("job") or self.prepared.get("source") or "JARVIS",
            )
            if self.transport is None and self.open_connect:
                launch_handoff(handoff)
            self.connect_handoff = handoff
            self.start_approved = False
            result = dict(self.prepared)
            result["connect_handoff"] = handoff
            result["started"] = False
            return result
        except (PrintJobError, BambuConnectError, OSError) as exc:
            self.last_error = str(exc)
            self.start_approved = False
            return None

    def _job_control(self, action: str, allowed_states: set):
        self.last_error = None
        if not self.enabled:
            self.last_error = "Print control is off. Enable PRINT first."
            return None
        if not PHYSICAL_PRINTER_COMMANDS:
            self.last_error = "Physical printer commands are disabled."
            return None
        state = str(self._snapshot().get("state") or "").upper()
        if action != "stop" and state not in allowed_states:
            self.last_error = f"The printer is {state or 'not printing'}."
            return None
        try:
            handoff = open_handoff()
            handoff["command"] = action
            if self.transport is None and self.open_connect:
                launch_handoff(handoff)
            self.connect_handoff = handoff
            return handoff
        except BambuConnectError as exc:
            self.last_error = str(exc)
            return None

    def pause_print(self):
        return self._job_control("pause", {"RUNNING", "PREPARE", "SLICING"})

    def resume_print(self):
        return self._job_control("resume", {"PAUSE", "PAUSED"})

    def cancel_print(self):
        return self._job_control("stop", {"RUNNING", "PAUSE", "PAUSED", "PREPARE", "SLICING"})


def spoken_slice_result(result, failure=None) -> str:
    if not result:
        return failure or "The model could not be sliced."
    length = ""
    if result.get("filament_mm") is not None:
        length = f" Filament length is {result['filament_mm']} millimetres."
    return (
        f"Sliced {result.get('source') or 'the model'} for the P2S with a {result.get('nozzle_mm')} millimetre nozzle "
        f"and {result.get('material')}"
        f"{' ' + result['filament_colour'] if result.get('filament_colour') else ''}. "
        f"Build plate is {result.get('bed_type') or DEFAULT_BED_TYPE}. "
        f"Estimated print time is {result.get('time_text')}. "
        f"Estimated filament is {result.get('filament_g')} grams.{length} "
        "The printer was not contacted and no print was started."
    )


def spoken_prepare_result(prepared, failure=None) -> str:
    if not prepared:
        return failure or "The print could not be prepared."
    slot = (prepared.get("slot") or {}).get("label")
    material = prepared.get("material")
    return (
        f"Prepared {prepared.get('source') or 'the model'} for the P2S using AMS slot {slot} with {material}. "
        "The sliced file was uploaded and checked. A print was not started."
    )


def printer_state_text(snapshot: dict | None) -> str:
    snapshot = snapshot or {}
    state = snapshot.get("state") or "unknown"
    parts = [f"The printer is {state}."]
    if snapshot.get("progress_percent") is not None:
        parts.append(f"Progress is {snapshot.get('progress_percent')} percent.")
    if snapshot.get("time_remaining_min") is not None:
        parts.append(f"About {snapshot.get('time_remaining_min')} minutes remain.")
    elif snapshot.get("time_remaining") is not None:
        parts.append(f"About {snapshot.get('time_remaining')} minutes remain.")
    if snapshot.get("layer_num") is not None and snapshot.get("total_layer_num") is not None:
        parts.append(f"Layer {snapshot.get('layer_num')} of {snapshot.get('total_layer_num')}.")
    return " ".join(parts)


def spoken_connect_handoff(result, failure=None, snapshot=None) -> str:
    if not result:
        return failure or "Bambu Connect was not opened. A print was not started."
    live = printer_state_text(snapshot)
    if result.get("kind") == "import":
        return (
            "Bambu Connect was opened with the sliced file. "
            f"{live} Opening Connect does not start the print. "
            "Confirm Import Gcode 3MF, then Send, in Bambu Connect."
        )
    command = result.get("command") or "control"
    action = {"pause": "Pause", "resume": "Resume", "stop": "Stop Printing"}.get(command, command)
    verb = {"pause": "pause", "resume": "resume", "stop": "stop"}.get(command, "change")
    return (
        f"Bambu Connect was opened for {action}. {live} "
        f"JARVIS did not {verb} the printer. "
        f"Use {action} in Bambu Connect, or the printer screen."
    )
