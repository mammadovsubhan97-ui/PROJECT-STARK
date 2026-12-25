"""Bambu Lab P2S LAN status and validated job-control commands over MQTT.

Status uses a subscribe plus a read-only dump. Print, pause, resume, and stop
are published only when the print agent asks. Heat, motion, and raw G-code stay
blocked. The module uses the Python standard library only.
"""

import json
import socket
import ssl
import struct
import threading
import time
import uuid

MQTT_PORT = 8883
MQTT_USER = "bblp"
KEEPALIVE = 30
CONNECT_TIMEOUT = 8


class BambuLanError(RuntimeError):
    """The printer status session failed."""


def encode_remaining_length(length: int) -> bytes:
    out = bytearray()
    while True:
        byte = length % 128
        length //= 128
        if length:
            byte |= 0x80
        out.append(byte)
        if not length:
            return bytes(out)


def encode_string(text: str) -> bytes:
    data = text.encode("utf-8")
    return struct.pack("!H", len(data)) + data


def mqtt_connect_packet(client_id: str, username: str, password: str) -> bytes:
    payload = encode_string(client_id) + encode_string(username) + encode_string(password)
    variable = encode_string("MQTT") + bytes([4, 0xC2]) + struct.pack("!H", KEEPALIVE)
    body = variable + payload
    return bytes([0x10]) + encode_remaining_length(len(body)) + body


def mqtt_subscribe_packet(topic: str, packet_id: int = 1) -> bytes:
    body = struct.pack("!H", packet_id) + encode_string(topic) + bytes([0])
    return bytes([0x82]) + encode_remaining_length(len(body)) + body


def mqtt_ping_packet() -> bytes:
    return b"\xC0\x00"


def mqtt_disconnect_packet() -> bytes:
    return b"\xE0\x00"


def mqtt_publish_packet(topic: str, payload: str, packet_id: int | None = None) -> bytes:
    body = encode_string(topic)
    header = 0x30
    if packet_id is not None:
        header = 0x32
        body += struct.pack("!H", packet_id)
    body += payload.encode("utf-8")
    return bytes([header]) + encode_remaining_length(len(body)) + body


READ_ONLY_REQUESTS = (
    '{"pushing":{"sequence_id":"1","command":"pushall"}}',
    '{"info":{"sequence_id":"2","command":"get_version"}}',
)


def read_remaining_length(sock) -> int:
    multiplier = 1
    value = 0
    for _ in range(4):
        raw = sock.recv(1)
        if not raw:
            raise BambuLanError("The printer closed the status connection.")
        byte = raw[0]
        value += (byte & 127) * multiplier
        if not byte & 128:
            return value
        multiplier *= 128
    raise BambuLanError("The printer sent an invalid MQTT length.")


def read_packet(sock):
    header = sock.recv(1)
    if not header:
        raise BambuLanError("The printer closed the status connection.")
    length = read_remaining_length(sock)
    payload = b""
    while len(payload) < length:
        chunk = sock.recv(length - len(payload))
        if not chunk:
            raise BambuLanError("The printer closed the status connection.")
        payload += chunk
    return header[0], payload


def parse_publish(packet_type: int, payload: bytes):
    if packet_type >> 4 != 3:
        return None
    if len(payload) < 2:
        return None
    topic_len = struct.unpack("!H", payload[:2])[0]
    topic = payload[2:2 + topic_len].decode("utf-8", "replace")
    qos = (packet_type >> 1) & 0x03
    offset = 2 + topic_len + (2 if qos else 0)
    body = payload[offset:]
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return topic, data


def _number(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _remain(value):
    number = _number(value)
    if number is None:
        return None
    if number < 0:
        return None
    return int(number)


def parse_ams_slots(print_obj: dict) -> list:
    ams = (print_obj or {}).get("ams") or {}
    units = ams.get("ams") or []
    slots = []
    for unit in units:
        unit_id = str(unit.get("id", "0"))
        humidity = unit.get("humidity")
        for tray in unit.get("tray") or []:
            colour = str(tray.get("tray_color") or "").strip()
            if len(colour) >= 6:
                colour = "#" + colour[:6]
            else:
                colour = None
            slot_id = str(tray.get("id", ""))
            try:
                label = f"A{int(slot_id) + 1}" if 0 <= int(slot_id) <= 3 else slot_id
            except ValueError:
                label = slot_id
            slots.append({
                "ams_id": unit_id,
                "slot": slot_id,
                "label": label,
                "material": tray.get("tray_type") or tray.get("tray_sub_brands") or None,
                "color": colour,
                "remain_percent": _remain(tray.get("remain")),
                "humidity": humidity,
                "tray_info_idx": tray.get("tray_info_idx"),
                "empty": not bool(tray.get("tray_type") or tray.get("tray_info_idx")),
            })
    return slots


STATUS_SNAPSHOT_KEYS = {"gcode_state", "mc_percent", "nozzle_temper"}
KEEP_IF_OMITTED = ("ams", "vt_tray", "lights_report", "upgrade_state")


def merge_report(base, delta):
    if not isinstance(delta, dict):
        return delta
    merged = dict(base) if isinstance(base, dict) else {}
    for key, value in delta.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_report(merged[key], value)
        else:
            merged[key] = value
    return merged


def is_status_snapshot(print_obj) -> bool:
    return isinstance(print_obj, dict) and STATUS_SNAPSHOT_KEYS.issubset(print_obj)


def apply_report(base, delta):
    """Merge a printer delta, or replace job state when a full status dump arrives."""
    if not isinstance(delta, dict):
        return delta
    print_delta = delta.get("print")
    if not is_status_snapshot(print_delta):
        return merge_report(base, delta)
    merged = dict(base) if isinstance(base, dict) else {}
    previous = merged.get("print") if isinstance(merged.get("print"), dict) else {}
    replaced = dict(print_delta)
    for key in KEEP_IF_OMITTED:
        if key not in replaced and key in previous:
            replaced[key] = previous[key]
    merged["print"] = replaced
    for key, value in delta.items():
        if key == "print":
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_report(merged[key], value)
        else:
            merged[key] = value
    return merged


def parse_firmware(payload: dict):
    info = (payload or {}).get("info") or {}
    modules = info.get("module") or info.get("modules") or []
    versions = {}
    if isinstance(modules, list):
        for item in modules:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            version = item.get("sw_ver") or item.get("sw_ver_new")
            if name and version:
                versions[str(name)] = str(version)
    ota = versions.get("ota") or versions.get("rv1126") or versions.get("esp32")
    return ota or (next(iter(versions.values()), None) if versions else None)


def parse_printer_report(payload: dict) -> dict:
    print_obj = (payload or {}).get("print") or payload or {}
    remaining = _number(print_obj.get("mc_remaining_time"))
    percent = _number(print_obj.get("mc_percent"))
    nozzle = print_obj.get("nozzle_diameter")
    if isinstance(nozzle, list):
        nozzle = nozzle[0] if nozzle else None
    if nozzle in (None, ""):
        device = print_obj.get("device") or {}
        infos = ((device.get("nozzle") or {}).get("info") or [])
        if infos and isinstance(infos[0], dict):
            nozzle = infos[0].get("diameter")
    layer = _number(print_obj.get("layer_num"))
    total_layers = _number(print_obj.get("total_layer_num"))
    hms = []
    for item in print_obj.get("hms") or []:
        if isinstance(item, dict):
            hms.append(f"{item.get('attr')}:{item.get('code')}")
        elif item:
            hms.append(str(item))
    return {
        "state": print_obj.get("gcode_state") or print_obj.get("stg_cur") or "unknown",
        "progress_percent": None if percent is None else int(percent),
        "time_remaining_min": None if remaining is None else int(remaining),
        "layer_num": None if layer is None else int(layer),
        "total_layer_num": None if total_layers is None else int(total_layers),
        "temperatures": {
            "nozzle": _number(print_obj.get("nozzle_temper")),
            "nozzle_target": _number(print_obj.get("nozzle_target_temper")),
            "bed": _number(print_obj.get("bed_temper")),
            "bed_target": _number(print_obj.get("bed_target_temper")),
        },
        "nozzle_mm": None if nozzle in (None, "") else str(nozzle),
        "ams_slots": parse_ams_slots(print_obj),
        "wifi": print_obj.get("wifi_signal"),
        "firmware": parse_firmware(payload) or print_obj.get("sw_ver"),
        "print_error": print_obj.get("print_error") or 0,
        "fail_reason": print_obj.get("fail_reason") or 0,
        "hms": hms,
        "sdcard": print_obj.get("sdcard"),
        "subtask_name": print_obj.get("subtask_name"),
        "print_type": print_obj.get("print_type"),
        "stg_cur": print_obj.get("stg_cur"),
    }


class BambuLanClient:
    def __init__(self):
        self._lock = threading.Lock()
        self._sock = None
        self._thread = None
        self._stop = threading.Event()
        self._wanted = False
        self.host = None
        self.serial = None
        self._access_code = None
        self.connected = False
        self.reconnecting = False
        self.last_error = None
        self.last_report = None
        self.last_raw = None
        self.last_update = None
        self.firmware = None

    def configure(self, host: str, serial: str, access_code: str):
        with self._lock:
            self.host = host
            self.serial = serial
            self._access_code = access_code

    def snapshot(self) -> dict:
        report = dict(self.last_report or {})
        return {
            "connected": self.connected,
            "reconnecting": self.reconnecting,
            "host": self.host,
            "serial": self.serial,
            "state": report.get("state") or ("connected" if self.connected else "offline"),
            "progress_percent": report.get("progress_percent"),
            "time_remaining_min": report.get("time_remaining_min"),
            "layer_num": report.get("layer_num"),
            "total_layer_num": report.get("total_layer_num"),
            "temperatures": report.get("temperatures"),
            "nozzle_mm": report.get("nozzle_mm"),
            "ams_slots": report.get("ams_slots") or [],
            "firmware": self.firmware or report.get("firmware"),
            "print_error": report.get("print_error") or 0,
            "fail_reason": report.get("fail_reason") or 0,
            "hms": report.get("hms") or [],
            "sdcard": report.get("sdcard"),
            "subtask_name": report.get("subtask_name"),
            "print_type": report.get("print_type"),
            "stg_cur": report.get("stg_cur"),
            "last_error": self.last_error,
            "last_update": self.last_update,
        }

    def start(self):
        if not self.host or not self.serial or not self._access_code:
            raise BambuLanError("Save the printer IP, serial number, and LAN access code first.")
        self._wanted = True
        self._stop.clear()
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="bambu-lan", daemon=True)
        self._thread.start()

    def request_status(self) -> bool:
        sock = self._sock
        if sock is None or not self.connected or not self.serial:
            return False
        topic = f"device/{self.serial}/request"
        try:
            with self._lock:
                for payload in READ_ONLY_REQUESTS:
                    sock.sendall(mqtt_publish_packet(topic, payload))
            return True
        except OSError as exc:
            self.last_error = str(exc)
            return False

    def publish_command(self, payload: dict):
        allowed = {"pause", "resume", "stop", "project_file"}
        command = ((payload or {}).get("print") or {}).get("command")
        if command not in allowed:
            raise BambuLanError("That printer command is not allowed.")
        sock = self._sock
        if sock is None or not self.connected:
            raise BambuLanError("The printer is not connected.")
        topic = f"device/{self.serial}/request"
        packet = mqtt_publish_packet(topic, json.dumps(payload, separators=(",", ":")), packet_id=2)
        with self._lock:
            sock.sendall(packet)

    def stop(self):
        self._wanted = False
        self._stop.set()
        self._close()
        self.connected = False
        self.reconnecting = False

    def _close(self):
        sock = self._sock
        self._sock = None
        if sock is None:
            return
        try:
            sock.sendall(mqtt_disconnect_packet())
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def _open(self):
        raw = socket.create_connection((self.host, MQTT_PORT), timeout=CONNECT_TIMEOUT)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        sock = context.wrap_socket(raw, server_hostname=self.host)
        sock.settimeout(CONNECT_TIMEOUT)
        client_id = "jarvis-" + uuid.uuid4().hex[:12]
        sock.sendall(mqtt_connect_packet(client_id, MQTT_USER, self._access_code))
        packet_type, payload = read_packet(sock)
        if packet_type != 0x20 or len(payload) < 2 or payload[1] != 0:
            sock.close()
            raise BambuLanError("The printer refused the LAN access code.")
        topic = f"device/{self.serial}/report"
        sock.sendall(mqtt_subscribe_packet(topic))
        request_topic = f"device/{self.serial}/request"
        for payload in READ_ONLY_REQUESTS:
            sock.sendall(mqtt_publish_packet(request_topic, payload))
        sock.settimeout(1.0)
        return sock

    def _run(self):
        delay = 2
        while self._wanted and not self._stop.is_set():
            try:
                self.reconnecting = self.last_report is not None
                sock = self._open()
                self._sock = sock
                self.connected = True
                self.reconnecting = False
                self.last_error = None
                self.last_raw = None
                self.last_report = None
                delay = 2
                last_ping = time.time()
                while self._wanted and not self._stop.is_set():
                    try:
                        packet_type, payload = read_packet(sock)
                    except socket.timeout:
                        if time.time() - last_ping >= KEEPALIVE / 2:
                            sock.sendall(mqtt_ping_packet())
                            last_ping = time.time()
                        continue
                    parsed = parse_publish(packet_type, payload)
                    if not parsed:
                        continue
                    _topic, data = parsed
                    self.last_raw = apply_report(self.last_raw, data)
                    firmware = parse_firmware(self.last_raw)
                    if firmware:
                        self.firmware = firmware
                    self.last_report = parse_printer_report(self.last_raw)
                    self.last_update = time.time()
            except Exception as exc:
                self.last_error = str(exc)
                self.connected = False
                self._close()
                if not self._wanted or self._stop.is_set():
                    break
                self.reconnecting = True
                self._stop.wait(delay)
                delay = min(delay * 2, 30)
        self.connected = False
        self.reconnecting = False
        self._close()


def spoken_printer_status(snapshot: dict) -> str:
    if not snapshot.get("credentials_saved"):
        return (
            "The printer connection details are not saved yet. "
            "On the P2S screen, open Settings, then LAN Only, and read the IP address and LAN access code. "
            "The serial number is under Settings, then Device. "
            "The printer was not contacted."
        )
    if not snapshot.get("connect_approved"):
        return "Printer connection is waiting for approval. The printer was not contacted."
    if snapshot.get("reconnecting"):
        return "The printer connection dropped. JARVIS is reconnecting."
    if not snapshot.get("printer_connected"):
        error = snapshot.get("connection_error")
        if error:
            return f"The printer is not connected. {error}"
        return "The printer is not connected."
    temps = snapshot.get("temperatures") or {}
    nozzle = temps.get("nozzle")
    bed = temps.get("bed")
    if snapshot.get("cancelled_job") or str(snapshot.get("state") or "").lower() == "cancelled":
        parts = ["The previous P2S job was cancelled. The printer is idle and can accept a new job."]
    else:
        parts = [f"The P2S is {snapshot.get('state') or 'connected'}."]
    if nozzle is not None:
        parts.append(f"Nozzle temperature is {nozzle} degrees.")
    if bed is not None:
        parts.append(f"Bed temperature is {bed} degrees.")
    if snapshot.get("progress_percent") is not None:
        parts.append(f"Progress is {snapshot.get('progress_percent')} percent.")
    remaining = snapshot.get("time_remaining_min")
    if remaining is None:
        remaining = snapshot.get("time_remaining")
    if remaining is not None:
        parts.append(f"About {remaining} minutes remain.")
    if snapshot.get("layer_num") is not None and snapshot.get("total_layer_num") is not None:
        parts.append(f"Layer {snapshot.get('layer_num')} of {snapshot.get('total_layer_num')}.")
    if snapshot.get("nozzle_mm"):
        parts.append(f"The installed nozzle is {snapshot.get('nozzle_mm')} millimetres.")
    if snapshot.get("firmware"):
        parts.append(f"Firmware is {snapshot.get('firmware')}.")
    slots = snapshot.get("ams_slots") or []
    if slots:
        described = []
        for slot in slots:
            material = slot.get("material") or "empty"
            colour = slot.get("color") or "unknown colour"
            remain = slot.get("remain_percent")
            extra = f", {remain} percent remaining" if remain is not None else ""
            described.append(f"{slot.get('label') or slot.get('slot')} {material} {colour}{extra}")
        parts.append("AMS 2 Pro: " + "; ".join(described) + ".")
    else:
        parts.append("AMS slot details are not in the latest printer report.")
    return " ".join(parts)
