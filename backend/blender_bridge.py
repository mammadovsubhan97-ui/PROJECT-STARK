"""Authenticated localhost client for the trusted Blender bridge."""

import json
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
BLENDER_BIN = Path("/Applications/Blender.app/Contents/MacOS/Blender")


class BlenderBridgeError(RuntimeError):
    """The Blender bridge is unavailable or refused the request."""

    def __init__(self, message, code="bridge"):
        super().__init__(message)
        self.code = code


class BlenderBridge:
    def __init__(self, project_root, port=DEFAULT_PORT):
        self.project_root = Path(project_root)
        self.port = int(port)
        self.token = ""
        self.enabled = False
        self.process = None
        self.log_path = self.project_root / "projects" / "blender" / "bridge.log"
        self.bootstrap = self.project_root / "blender" / "stark_bridge" / "bootstrap.py"
        self._log_handle = None

    def enable(self):
        if self.enabled and self.token:
            return self.token
        self.token = secrets.token_hex(24)
        self.enabled = True
        return self.token

    def revoke(self):
        if self.enabled and self.token and self._port_open():
            try:
                self.request("revoke", {}, timeout=3)
            except BlenderBridgeError:
                pass
        self.enabled = False
        self.token = ""
        if self._log_handle:
            try:
                self._log_handle.close()
            except OSError:
                pass
            self._log_handle = None

    def _port_open(self):
        try:
            with socket.create_connection((HOST, self.port), timeout=0.3):
                return True
        except OSError:
            return False

    def blender_running(self):
        try:
            result = subprocess.run(
                ["/usr/bin/pgrep", "-x", "Blender"],
                check=False,
                capture_output=True,
                text=True,
            )
        except OSError:
            return False
        return result.returncode == 0 and bool(result.stdout.strip())

    def ensure_session(self, background=False):
        if not self.enabled or not self.token:
            raise BlenderBridgeError("Blender control is off. Enable BLEND first.", "permission_denied")
        if self._port_open():
            self.request("status", {})
            return
        if self.blender_running():
            raise BlenderBridgeError(
                "Blender is already open without the STARK bridge. "
                "The open scene was left unchanged. Close Blender, then ask again.",
                "blender_open_without_bridge",
            )
        if not BLENDER_BIN.is_file():
            raise BlenderBridgeError("Blender is not running. It is not installed in Applications.", "blender_not_running")
        env = os.environ.copy()
        env["STARK_BLENDER_TOKEN"] = self.token
        env["STARK_BLENDER_PORT"] = str(self.port)
        command = [str(BLENDER_BIN), "--python", str(self.bootstrap)]
        if background:
            command.insert(1, "--background")
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = open(self.log_path, "w", encoding="utf-8")
        self.process = subprocess.Popen(
            command,
            cwd=str(self.project_root),
            env=env,
            stdout=self._log_handle,
            stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 30
        last_error = None
        while time.time() < deadline:
            if self._port_open():
                try:
                    status = self.request("status", {})
                    if status.get("units") == "mm":
                        return
                    last_error = "The Blender bridge handshake did not confirm millimetre units."
                except BlenderBridgeError as exc:
                    last_error = str(exc)
            if self.process.poll() is not None:
                break
            time.sleep(0.2)
        detail = self._startup_log()
        if last_error:
            raise BlenderBridgeError(
                f"The authenticated Blender handshake did not complete. {last_error}{detail}",
                "bridge_disconnected",
            )
        raise BlenderBridgeError(
            f"The Blender bridge is disconnected.{detail}",
            "bridge_disconnected",
        )

    def _startup_log(self):
        try:
            if self._log_handle:
                self._log_handle.flush()
            text = self.log_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""
        if not text:
            return ""
        tail = " ".join(text.splitlines()[-8:])
        return f" Blender startup log: {tail}"

    def request(self, op, params=None, timeout=20):
        if not self.enabled or not self.token:
            raise BlenderBridgeError("Blender control is off. Enable BLEND first.", "permission_denied")
        payload = json.dumps({"token": self.token, "op": op, "params": params or {}}) + "\n"
        try:
            with socket.create_connection((HOST, self.port), timeout=timeout) as conn:
                conn.sendall(payload.encode("utf-8"))
                data = b""
                while b"\n" not in data and len(data) < 1_000_000:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
        except OSError as exc:
            raise BlenderBridgeError("The Blender bridge is disconnected.", "bridge_disconnected") from exc
        try:
            response = json.loads(data.decode("utf-8").split("\n", 1)[0])
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BlenderBridgeError("The Blender bridge returned an unreadable reply.", "bridge_disconnected") from exc
        if not response.get("ok"):
            message = response.get("error") or "The Blender operation failed."
            code = "invalid_token" if "not authenticated" in message.lower() else "operation_failed"
            raise BlenderBridgeError(message if code == "operation_failed" else "The Blender session token was rejected.", code)
        return response.get("result") or {}
