"""Trusted STARK bridge. Listens on localhost only after an authenticated session starts."""

bl_info = {
    "name": "STARK Engineering Bridge",
    "author": "PROJECT STARK",
    "version": (1, 0, 0),
    "blender": (4, 0, 0),
    "location": "Background",
    "description": "Authenticated localhost bridge for validated STARK operations.",
    "category": "System",
}

import json
import os
import queue
import socket
import threading

import bpy

try:
    from .ops import BlenderOpError, run_operation
except ImportError:
    from ops import BlenderOpError, run_operation

HOST = "127.0.0.1"
_server = None
_thread = None
_token = ""
_inbox = queue.Queue()
_timer_registered = False


class _Request:
    def __init__(self, payload):
        self.payload = payload
        self.event = threading.Event()
        self.response = None


def _authorized(payload):
    token = str((payload or {}).get("token") or "")
    return bool(_token) and token == _token


def _handle_payload(payload):
    if not _authorized(payload):
        return {"ok": False, "error": "The Blender session is not authenticated."}
    op = str(payload.get("op") or "")
    if op == "revoke":
        stop_server()
        return {"ok": True, "result": {"revoked": True}}
    try:
        result = run_operation(op, payload.get("params") or {})
        return {"ok": True, "result": result}
    except BlenderOpError as exc:
        return {"ok": False, "error": str(exc)}
    except Exception as exc:
        return {"ok": False, "error": f"The Blender operation failed: {exc}"}


def _process_inbox():
    while True:
        try:
            request = _inbox.get_nowait()
        except queue.Empty:
            break
        request.response = _handle_payload(request.payload)
        request.event.set()
    return 0.05 if _server else None


def _serve(sock):
    while _server is sock:
        try:
            conn, address = sock.accept()
        except socket.timeout:
            continue
        except OSError:
            if _server is sock:
                print("[STARK] Blender bridge accept loop stopped.", flush=True)
            break
        if address[0] not in {"127.0.0.1", "::1"}:
            conn.close()
            continue
        with conn:
            conn.settimeout(20)
            data = b""
            while b"\n" not in data and len(data) < 65536:
                try:
                    chunk = conn.recv(4096)
                except socket.timeout:
                    break
                if not chunk:
                    break
                data += chunk
            try:
                payload = json.loads(data.decode("utf-8").split("\n", 1)[0])
            except (UnicodeDecodeError, json.JSONDecodeError):
                conn.sendall(b'{"ok": false, "error": "The request is not valid JSON."}\n')
                continue
            request = _Request(payload)
            _inbox.put(request)
            if not request.event.wait(20):
                conn.sendall(b'{"ok": false, "error": "The Blender operation timed out."}\n')
                continue
            conn.sendall((json.dumps(request.response) + "\n").encode("utf-8"))


def start_server(token=None, port=None):
    global _server, _thread, _token, _timer_registered
    _token = str(token or os.environ.get("STARK_BLENDER_TOKEN") or "")
    if not _token:
        raise RuntimeError("The Blender bridge needs a session token.")
    listen_port = int(port or os.environ.get("STARK_BLENDER_PORT") or "8765")
    if _server:
        return listen_port
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((HOST, listen_port))
    sock.listen(4)
    sock.settimeout(0.5)
    _server = sock
    _thread = threading.Thread(target=_serve, args=(sock,), daemon=True)
    _thread.start()
    if not _timer_registered:
        bpy.app.timers.register(_process_inbox, first_interval=0.05, persistent=True)
        _timer_registered = True
    print(f"[STARK] Trusted add-on registered. Blender bridge listening on {HOST}:{listen_port}", flush=True)
    return listen_port


def stop_server():
    global _server, _thread, _token, _timer_registered
    sock = _server
    _server = None
    _token = ""
    if sock:
        try:
            sock.close()
        except OSError:
            pass
    _thread = None
    _timer_registered = False
    print("[STARK] Blender bridge stopped.", flush=True)


def register():
    if os.environ.get("STARK_BLENDER_TOKEN"):
        start_server()


def unregister():
    stop_server()
