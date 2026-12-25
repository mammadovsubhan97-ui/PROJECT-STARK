"""P2S internal-storage file tunnel on TCP port 6000.

Bambu Studio sends LAN jobs to the printer cache over this TLS service, then
starts the job with a brtc://emmc URL. This module uploads and checks a file.
It does not start a print.
"""

from __future__ import annotations

import hashlib
import json
import socket
import ssl
import struct
from pathlib import Path

MAGIC_LOGIN = 0x0101013F
MAGIC_CTRL = 0x0102013F
MTYPE_SETUP = 12291
MTYPE_JSON = 12289
RESULT_OK = 0
RESULT_CONTINUE = 1
RESULT_EXISTS = 19
RESULT_STORAGE_UNAVAILABLE = 17


class TunnelError(RuntimeError):
    """The printer file tunnel rejected the request."""


def frame_header(payload_len: int, magic: int, seq: int) -> bytes:
    return struct.pack("<III", payload_len, magic, seq) + b"\x00\x00\x00\x00"


def login_payload(username: str, access_code: str) -> bytes:
    user = username.encode("ascii")[:8].ljust(8, b"\0")
    code = access_code.encode("ascii")[:8].ljust(8, b"\0")
    return user + code


def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


class BambuTunnel:
    def __init__(self, host: str, access_code: str, serial: str | None = None, timeout: float = 20.0):
        self.host = host
        self.access_code = access_code
        self.serial = serial or host
        self.timeout = timeout
        self._sock = None
        self._buf = bytearray()
        self._frame_seq = 1
        self._cmd_seq = 1

    def connect(self):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection((self.host, 6000), timeout=self.timeout)
        self._sock = context.wrap_socket(raw, server_hostname=self.serial)
        self._sock.settimeout(self.timeout)
        self._send_frame(MAGIC_LOGIN, login_payload("bblp", self.access_code))
        ack = self._read_frame()
        if ack is None:
            raise TunnelError("The printer file tunnel did not accept the LAN login.")
        setup = {
            "sequence": 0,
            "mtype": MTYPE_SETUP,
            "req": {
                "t_av": 0,
                "mtype": MTYPE_JSON,
                "peer_t": 3,
                "pid": "jarvis001",
                "ver": "02.03.00.00",
            },
        }
        self._send_frame(MAGIC_CTRL, _json_bytes(setup))
        reply = self._read_json()
        if not reply or reply.get("result") not in (None, RESULT_OK):
            raise TunnelError("The printer file tunnel setup failed.")

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def media_ability(self) -> dict:
        return self._rpc(7, {"peer": "studio", "api_version": 2})

    def upload_storage(self) -> list:
        reply = self.media_ability()
        body = reply.get("reply") or {}
        storage = body.get("upload_storage") or body.get("storage") or []
        return [str(item) for item in storage]

    def list_models(self, storage: str = "emmc") -> list:
        reply = self._rpc(1, {
            "type": "model",
            "api_version": 2,
            "notify": "DETAIL",
            "storage": storage,
        })
        result = reply.get("result")
        if result == RESULT_STORAGE_UNAVAILABLE:
            return []
        if result not in (RESULT_OK, RESULT_CONTINUE, None):
            raise TunnelError(f"The printer could not list internal files (result {result}).")
        files = (reply.get("reply") or {}).get("file_lists") or []
        return [item for item in files if isinstance(item, dict)]

    def upload_model(self, local_path: Path, remote_name: str, storage: str = "emmc") -> dict:
        data = local_path.read_bytes()
        digest = hashlib.md5(data).hexdigest()
        seq = self._next_cmd()
        self._send_json({
            "cmdtype": 5,
            "sequence": seq,
            "req": {
                "type": "model",
                "storage": storage,
                "path": remote_name,
                "total": len(data),
            },
        })
        init = self._read_json()
        if not init:
            raise TunnelError("The printer did not start the internal-storage upload.")
        result = init.get("result")
        if result not in (RESULT_CONTINUE, RESULT_EXISTS):
            raise TunnelError(f"The printer refused the internal-storage upload (result {result}).")
        body = init.get("reply") or {}
        chunk_kb = int(body.get("chunk_size") or 0)
        offset = int(body.get("offset") or 0)
        if chunk_kb <= 0:
            raise TunnelError("The printer did not report an upload chunk size.")
        chunk_size = chunk_kb * 1024
        frag_id = 0
        while offset < len(data):
            end = min(offset + chunk_size, len(data))
            chunk = data[offset:end]
            req = {"frag_id": frag_id, "offset": offset, "size": len(chunk)}
            if end >= len(data):
                req["file_md5"] = digest
            payload = _json_bytes({
                "mtype": MTYPE_JSON,
                "cmdtype": 5,
                "sequence": seq,
                "req": req,
            }) + b"\n\n" + chunk
            self._send_frame(MAGIC_CTRL, payload)
            offset = end
            frag_id += 1
        final = self._read_json(timeout=60.0)
        if not final:
            raise TunnelError("The printer did not confirm the internal-storage upload.")
        if final.get("result") not in (RESULT_OK, RESULT_EXISTS):
            raise TunnelError(
                f"The printer rejected the internal-storage upload (result {final.get('result')})."
            )
        listed = self._matching_file(remote_name, len(data), storage)
        present = self._confirm_present(local_path, remote_name, storage)
        if not present and listed is None:
            raise TunnelError("The printer accepted the upload, but the internal file could not be confirmed.")
        return {
            "storage": storage,
            "remote_name": remote_name,
            "size": len(data),
            "md5": digest,
            "listed": listed,
            "present": present,
        }

    def _confirm_present(self, local_path: Path, remote_name: str, storage: str) -> bool:
        data = local_path.read_bytes()
        digest = hashlib.md5(data).hexdigest()
        seq = self._next_cmd()
        self._send_json({
            "cmdtype": 5,
            "sequence": seq,
            "req": {
                "type": "model",
                "storage": storage,
                "path": remote_name,
                "total": len(data),
            },
        })
        init = self._read_json()
        if not init or init.get("result") != RESULT_EXISTS:
            if init and init.get("result") == RESULT_CONTINUE:
                self._finish_upload(seq, data, digest, init)
            return False
        self._finish_upload(seq, data, digest, init)
        return True

    def _finish_upload(self, seq: int, data: bytes, digest: str, init: dict):
        body = init.get("reply") or {}
        chunk_kb = int(body.get("chunk_size") or 0)
        offset = int(body.get("offset") or 0)
        if chunk_kb <= 0:
            raise TunnelError("The printer did not report an upload chunk size.")
        chunk_size = chunk_kb * 1024
        frag_id = 0
        while offset < len(data):
            end = min(offset + chunk_size, len(data))
            chunk = data[offset:end]
            req = {"frag_id": frag_id, "offset": offset, "size": len(chunk)}
            if end >= len(data):
                req["file_md5"] = digest
            payload = _json_bytes({
                "mtype": MTYPE_JSON,
                "cmdtype": 5,
                "sequence": seq,
                "req": req,
            }) + b"\n\n" + chunk
            self._send_frame(MAGIC_CTRL, payload)
            offset = end
            frag_id += 1
        final = self._read_json(timeout=60.0)
        if not final or final.get("result") not in (RESULT_OK, RESULT_EXISTS):
            raise TunnelError("The printer did not confirm the internal-storage upload.")

    def _matching_file(self, remote_name: str, size: int, storage: str):
        for label in (storage, "internal", "udisk"):
            try:
                files = self.list_models(label)
            except TunnelError:
                continue
            for item in files:
                name = str(item.get("name") or Path(str(item.get("path") or "")).name)
                if name == remote_name:
                    listed_size = item.get("size")
                    if listed_size not in (None, "", size) and int(listed_size) != size:
                        raise TunnelError("The uploaded file size did not match the sliced file.")
                    return {"name": name, "size": listed_size, "storage": label}
        return None

    def _rpc(self, cmdtype: int, req: dict) -> dict:
        seq = self._next_cmd()
        self._send_json({"cmdtype": cmdtype, "sequence": seq, "req": req})
        reply = self._read_json()
        if not reply:
            raise TunnelError("The printer file tunnel did not reply.")
        return reply

    def _next_cmd(self) -> int:
        seq = self._cmd_seq
        self._cmd_seq += 1
        return seq

    def _send_json(self, payload: dict):
        body = dict(payload)
        body.setdefault("mtype", MTYPE_JSON)
        self._send_frame(MAGIC_CTRL, _json_bytes(body))

    def _send_frame(self, magic: int, payload: bytes):
        if self._sock is None:
            raise TunnelError("The printer file tunnel is not connected.")
        header = frame_header(len(payload), magic, self._frame_seq)
        self._frame_seq += 1
        self._sock.sendall(header)
        if payload:
            self._sock.sendall(payload)

    def _read_json(self, timeout: float | None = None) -> dict | None:
        frame = self._read_frame(timeout=timeout)
        if frame is None:
            return None
        text = frame.split(b"\n\n", 1)[0]
        try:
            payload = json.loads(text.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TunnelError("The printer file tunnel returned an unreadable reply.") from exc
        return payload if isinstance(payload, dict) else None

    def _read_frame(self, timeout: float | None = None) -> bytes | None:
        if self._sock is None:
            raise TunnelError("The printer file tunnel is not connected.")
        if timeout is not None:
            self._sock.settimeout(timeout)
        try:
            while True:
                if len(self._buf) >= 16:
                    payload_len = struct.unpack_from("<I", self._buf, 0)[0]
                    frame_len = 16 + payload_len
                    if len(self._buf) >= frame_len:
                        body = bytes(self._buf[16:frame_len])
                        del self._buf[:frame_len]
                        return body
                chunk = self._sock.recv(65536)
                if not chunk:
                    return None
                self._buf.extend(chunk)
        except socket.timeout:
            return None
        finally:
            if timeout is not None and self._sock is not None:
                self._sock.settimeout(self.timeout)


def upload_emmc(host: str, access_code: str, local_path: Path, remote_name: str, serial: str | None = None) -> dict:
    tunnel = BambuTunnel(host, access_code, serial=serial)
    try:
        tunnel.connect()
        storage = tunnel.upload_storage()
        if "emmc" not in storage:
            raise TunnelError("The printer does not offer internal storage for this upload.")
        return tunnel.upload_model(local_path, remote_name, "emmc")
    except (OSError, ssl.SSLError, TunnelError) as exc:
        if isinstance(exc, TunnelError):
            raise
        raise TunnelError(f"The printer file tunnel failed: {exc}") from exc
    finally:
        tunnel.close()
