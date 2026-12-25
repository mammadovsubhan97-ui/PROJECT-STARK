import sys
import asyncio

try:
    sys.stdout.reconfigure(line_buffering=True)
    sys.stderr.reconfigure(line_buffering=True)
except Exception:
    pass

# Fix for asyncio subprocess support on Windows
# MUST BE SET BEFORE OTHER IMPORTS
if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

import socketio
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
import asyncio
import threading
import sys
import os
import time
import json
import uuid
from datetime import datetime
from pathlib import Path



# Ensure we can import ada
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import ada
import auth_gate
from app_paths import (
    credentials_dir,
    folder_aliases_path,
    memory_files_dir,
    packaged,
    projects_root,
    settings_path,
)
from cad_agent import CadAgent
from blender_agent import BlenderAgent
from print_agent import PrintAgent, spoken_connect_handoff
from code_session import CodeSession
from printer_credentials import CredentialError
import feature_flags
from authenticator import FaceAuthenticator
from hardware_control import hardware_control_event, normalize_hardware_mode
from kasa_agent import KasaAgent
from memory_store import (
    approved_memory_prompt,
    delete_memory_file,
    list_memory_files,
    load_index,
    set_approval,
    set_share_enabled,
    write_memory_file,
)
from memory_db import contains_secret, get_store, is_memory_question, redact_secrets, set_notice_handler
from vision_session import STOPPED, decode_camera_jpeg
from path_guard import PathAccessError, confine, open_nofollow
from audio_turn import launch_audio_route, normalize_audio_route, pcm_levels, public_error, uses_python_audio
from wake_word import WAKE_MODELS_MISSING, StandbyMicrophone, wake_models_available
from tool_policy import SENSITIVE_TOOLS, is_private_file, is_voice_confirmation, should_send_microphone_audio

# Create a Socket.IO server. Browser origins are limited to the Vite dev server.
def _cors_origin_allowed(origin, environ=None):
    return auth_gate.origin_allowed(origin or "")


sio = socketio.AsyncServer(
    async_mode='asgi',
    cors_allowed_origins=_cors_origin_allowed,
    cors_credentials=True,
)
app = FastAPI()
app_socketio = socketio.ASGIApp(sio, app)

@app.middleware("http")
async def require_launch_auth(request: Request, call_next):
    if not auth_gate.http_authorized(request.headers):
        return JSONResponse(status_code=401, content={"status": "unauthorized"})
    return await call_next(request)


PREVIEW_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src data:; frame-ancestors http://localhost:5173 http://127.0.0.1:5173"
    + (" file:" if packaged() else "")
)


@app.get("/code-preview/{preview_id}")
async def code_preview(preview_id: str):
    html = lab_code_session.preview_document(str(preview_id or ""))
    if not html:
        return Response(status_code=404)
    return HTMLResponse(
        content=html,
        headers={
            "Content-Security-Policy": PREVIEW_CSP,
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )

import signal

# --- SHUTDOWN HANDLER ---
def cad_engine():
    if audio_loop and getattr(audio_loop, "cad_agent", None):
        return audio_loop.cad_agent
    return lab_cad_agent


def signal_handler(sig, frame):
    print(f"\n[SERVER] Caught signal {sig}. Exiting gracefully...")
    # Clean up audio loop
    if audio_loop:
        try:
            print("[SERVER] Stopping Audio Loop...")
            audio_loop.stop() 
        except:
            pass
    # Force kill
    print("[SERVER] Force exiting...")
    os._exit(0)

signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)

# Global state
audio_loop = None
lab_cad_agent = CadAgent(project_root=projects_root())
lab_blender_agent = BlenderAgent(project_root=projects_root())
lab_print_agent = PrintAgent(project_root=projects_root())
lab_code_session = CodeSession()
_server_loop = None
_printer_dashboard_task = None
loop_task = None
standby_armed = False
wake_listener = None
_activating = False
pending_wake_ack = False
authenticator = None
kasa_agent = KasaAgent()

SETTINGS_FILE = str(settings_path())

DEFAULT_SETTINGS = {
    "face_auth_enabled": False, # Default OFF as requested
    "tool_permissions": {
        "generate_cad": True,
        "iterate_cad": True,
        "export_cad": True,
        "run_web_agent": True,
        "write_file": True,
        "read_directory": True,
        "read_file": True,
        "create_project": True,
        "switch_project": True,
        "list_projects": True
    },
    "printers": [], # List of {host, port, name, type}
    "kasa_devices": [], # List of {ip, alias, model}
    "camera_flipped": False, # Invert cursor horizontal direction
    "share_memories_with_gemini": False,
    "audio_route": "macos_voice_processing",
    "workstation_mode": False,
    "workstation_dashboard_display": "",
    "workstation_lab_display": "",
    "lab_presentation": False,
    "hardware_mode": "off",
}

SETTINGS = DEFAULT_SETTINGS.copy()

def load_settings():
    global SETTINGS
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, 'r') as f:
                loaded = json.load(f)
                # Merge with defaults to ensure new keys exist
                # Deep merge for tool_permissions would be better but shallow merge of top keys + tool_permissions check is okay for now
                for k, v in loaded.items():
                    if k == "tool_permissions" and isinstance(v, dict):
                         SETTINGS["tool_permissions"].update(v)
                    else:
                        SETTINGS[k] = v
            SETTINGS["audio_route"] = launch_audio_route(
                SETTINGS.get("audio_route"),
                os.environ.get("JARVIS_MIC_STATUS", ""),
            )
            print(f"Loaded settings keys: {sorted(SETTINGS.keys())}")
        except Exception as e:
            print(f"Error loading settings: {e}")

def save_settings():
    try:
        with open(SETTINGS_FILE, 'w') as f:
            json.dump(SETTINGS, f, indent=4)
        print("Settings saved.")
    except Exception as e:
        print(f"Error saving settings: {e}")

# Load on startup. Facial authentication cannot be turned on during this phase.
load_settings()
SETTINGS["audio_route"] = launch_audio_route(
    SETTINGS.get("audio_route"),
    os.environ.get("JARVIS_MIC_STATUS", ""),
)
if not feature_flags.FACE_AUTHENTICATION:
    SETTINGS["face_auth_enabled"] = False

authenticator = None
kasa_agent = KasaAgent(known_devices=SETTINGS.get("kasa_devices"))
MEMORY_DIR = memory_files_dir()
pending_web_prompts = {}
set_share_enabled(MEMORY_DIR, bool(SETTINGS.get("share_memories_with_gemini", False)))
get_store().set_share_enabled(bool(SETTINGS.get("share_memories_with_gemini", False)))
get_store().import_legacy(MEMORY_DIR)

def _broadcast_memory_notice(payload):
    async def broadcast():
        command = (payload or {}).get("command") or {}
        if command.get("message"):
            await sio.emit("status", {"msg": command["message"]})
            await sio.emit("memory_notice", {
                "action": command.get("action"),
                "message": command.get("message"),
                "copies": command.get("copies"),
                "memories": command.get("memories"),
                "turns": command.get("turns"),
            })
        suggestion = (payload or {}).get("suggestion")
        if suggestion:
            await sio.emit("memory_notice", {
                "action": "suggestion",
                "message": "A memory suggestion is waiting for approval.",
                "memory": suggestion,
            })
        await sio.emit("memory_state", _memory_state())

    try:
        asyncio.get_running_loop().create_task(broadcast())
    except RuntimeError:
        print("[MEMORY] Notice queued before the server loop was running.")

set_notice_handler(_broadcast_memory_notice)
# tool_permissions is now SETTINGS["tool_permissions"]

@app.on_event("startup")
async def startup_event():
    import sys
    print(f"[SERVER DEBUG] Startup Event Triggered")
    print(f"[SERVER DEBUG] Python Version: {sys.version}")
    try:
        loop = asyncio.get_running_loop()
        print(f"[SERVER DEBUG] Running Loop: {type(loop)}")
        policy = asyncio.get_event_loop_policy()
        print(f"[SERVER DEBUG] Current Policy: {type(policy)}")
    except Exception as e:
        print(f"[SERVER DEBUG] Error checking loop: {e}")

    if feature_flags.SMART_HOME_CONTROLS:
        print("[SERVER] Startup: Initializing Kasa Agent...")
        await kasa_agent.initialize()
    else:
        print("[SERVER] Smart home controls are disabled for this phase.")

@app.get("/status")
async def status():
    return {"status": "running", "service": "J.A.R.V.I.S Backend"}

@app.post("/input-result")
async def input_result(request: Request):
    if not audio_loop:
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    data = await request.json()
    await audio_loop.receive_input_result(data if isinstance(data, dict) else {})
    return {"status": "ok"}

@app.post("/control-result")
async def control_result(request: Request):
    """Electron reports a launch after it has checked the grant and destination."""
    if not audio_loop:
        return {"ok": False}
    try:
        data = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"ok": False})
    await audio_loop.receive_control_result(data if isinstance(data, dict) else {})
    return {"ok": True}

def _remember_loop():
    global _server_loop
    _server_loop = asyncio.get_running_loop()


def _publish_from_loop(event, payload):
    loop = _server_loop
    if loop is None:
        print(f"[SERVER] {event} publish skipped: server loop is unavailable", flush=True)
        return

    def _emit():
        asyncio.create_task(sio.emit(event, payload))

    try:
        if asyncio.get_running_loop() is loop:
            _emit()
            return
    except RuntimeError:
        pass
    loop.call_soon_threadsafe(_emit)


def _publish_code_state(payload):
    loop = _server_loop
    if loop is None:
        print("[RUN] state publish skipped: server loop is unavailable", flush=True)
        return

    def _emit():
        asyncio.create_task(sio.emit("code_state", payload))

    try:
        if asyncio.get_running_loop() is loop:
            _emit()
            return
    except RuntimeError:
        pass
    loop.call_soon_threadsafe(_emit)


def _announce_run_result(report: str):
    loop = _server_loop
    if not loop or not audio_loop or not report:
        return

    async def _send():
        await audio_loop.announce_run_result(report)

    def _schedule():
        asyncio.create_task(_send())

    try:
        if asyncio.get_running_loop() is loop:
            _schedule()
            return
    except RuntimeError:
        pass
    loop.call_soon_threadsafe(_schedule)


def _bind_code_publish():
    _remember_loop()
    lab_code_session.on_state = _publish_code_state
    lab_code_session.on_run_complete = _announce_run_result
    if audio_loop:
        audio_loop.code_session = lab_code_session
        audio_loop.on_code = _publish_code_state


@sio.event
async def connect(sid, environ, auth=None):
    if not auth_gate.socket_authorized(environ):
        origin = environ.get("HTTP_ORIGIN", "")
        cookie = environ.get("HTTP_COOKIE", "")
        authorization = environ.get("HTTP_AUTHORIZATION", "")
        print(
            "[SERVER] Rejected a Socket.IO connection that failed launch authentication. "
            f"origin_present={bool(origin)} origin_allowed={auth_gate.origin_allowed(origin)} "
            f"cookie_present={bool(auth_gate.parse_cookie(cookie).get(auth_gate.COOKIE_NAME))} "
            f"authorization_present={bool(auth_gate.bearer_token(authorization))}"
        )
        return False
    _bind_code_publish()

    print(f"Client connected: {sid}")
    await sio.emit('status', {'msg': 'Connected to J.A.R.V.I.S.'}, room=sid)

    if feature_flags.FACE_AUTHENTICATION and SETTINGS.get("face_auth_enabled", False):
        global authenticator

        async def on_auth_status(is_auth):
            print(f"[SERVER] Auth status change: {is_auth}")
            await sio.emit('auth_status', {'authenticated': is_auth})

        async def on_auth_frame(frame_b64):
            await sio.emit('auth_frame', {'image': frame_b64})

        if authenticator is None:
            authenticator = FaceAuthenticator(
                reference_image_path="reference.jpg",
                on_status_change=on_auth_status,
                on_frame=on_auth_frame
            )

        if authenticator.authenticated:
            await sio.emit('auth_status', {'authenticated': True})
        else:
            await sio.emit('auth_status', {'authenticated': False})
            asyncio.create_task(authenticator.start_authentication_loop())
    else:
        print("Face authentication is disabled for this phase.")
        await sio.emit('auth_status', {'authenticated': True}, room=sid)

    await sio.emit("blender_state", {"authorized": bool(lab_blender_agent.enabled)}, room=sid)
    await sio.emit("print_state", {"authorized": bool(lab_print_agent.enabled)}, room=sid)
    await sio.emit("code_state", lab_code_session.public_state(), room=sid)
    await sio.emit("printer_dashboard", lab_print_agent.dashboard(), room=sid)
    engine = cad_engine()
    restored = engine.current_payload() if engine else None
    if restored:
        restored = dict(restored)
        restored["restore"] = True
        await sio.emit("cad_data", restored, room=sid)
    _ensure_printer_dashboard_loop()

@sio.event
async def disconnect(sid):
    print(f"Client disconnected: {sid}")

def _close_wake_listener():
    global wake_listener
    listener = wake_listener
    wake_listener = None
    if listener is not None:
        listener.close()

def _bind_loop_standby(loop):
    loop.standby_enabled = standby_armed
    loop.on_wake = lambda: asyncio.create_task(sio.emit("wake_word", {}))
    loop.on_sleep = lambda: asyncio.create_task(sio.emit("sleep_state", {"standby": bool(loop.standby_enabled)}))

async def _publish_audio_mode(state, route, error=""):
    await sio.emit("audio_mode", {"state": state, "route": route, "error": error or ""})


async def _selftest_echo_cancellation():
    from voice_processing import VOICE_START_ATTEMPTS, run_selftest

    last_error = "macOS Echo Cancellation failed to start."
    for attempt in range(1, VOICE_START_ATTEMPTS + 1):
        report = await asyncio.to_thread(run_selftest)
        if report.get("ok") == "yes":
            return ""
        last_error = report.get("error") or last_error
        print(f"[SERVER] Echo Cancellation self-test attempt {attempt} failed: {last_error}", flush=True)
        await asyncio.sleep(0.35)
    return last_error


async def _prepare_audio_mode(loop, force=False):
    if loop is None:
        return False
    if uses_python_audio(loop.audio_route):
        await _publish_audio_mode("ready", "standard")
        return True
    await _publish_audio_mode("starting", "macos_voice_processing")
    try:
        await asyncio.to_thread(loop.ensure_voice_bridge, force)
    except Exception as exc:
        message = public_error(exc)
        loop._audio_mode_failed(message)
        print(f"[SERVER] {message}", flush=True)
        return False
    print("[SERVER] macOS Echo Cancellation is active for the built-in microphone and speakers.", flush=True)
    await _publish_audio_mode("ready", "macos_voice_processing")
    return True


def _start_wake_listener(device_index):
    global wake_listener
    if audio_loop is not None or not standby_armed:
        return
    if wake_listener is not None and wake_listener.running:
        return
    running = asyncio.get_running_loop()

    def on_wake():
        running.call_soon_threadsafe(lambda: asyncio.create_task(activate_from_wake()))

    route = "standard" if uses_python_audio(SETTINGS.get("audio_route")) else "macos_voice_processing"
    wake_listener = StandbyMicrophone(on_wake=on_wake, route=route, device_index=device_index)
    wake_listener.start()
    print("[WAKE] Standby is listening locally.", flush=True)

async def _publish_session_state(state, detail=""):
    global pending_wake_ack
    await sio.emit('gemini_status', {'state': state, 'detail': detail or ''})
    if state == "live" and audio_loop is not None and audio_loop.pending_ack:
        await audio_loop.send_wake_acknowledgement()
        pending_wake_ack = False

async def activate_from_wake():
    global _activating, pending_wake_ack
    if _activating or (audio_loop is not None and audio_loop.capture_enabled):
        return
    _activating = True
    try:
        _close_wake_listener()
        pending_wake_ack = True
        if audio_loop is not None:
            audio_loop.capture_enabled = True
            audio_loop.set_paused(False)
            audio_loop.pending_ack = True
            if audio_loop.session:
                await audio_loop.send_wake_acknowledgement()
                pending_wake_ack = False
        await sio.emit("wake_word", {})
    finally:
        _activating = False

@sio.event
async def set_standby(sid, data=None):
    global standby_armed
    requested = bool(data and data.get("enabled"))
    if requested and not wake_models_available():
        standby_armed = False
        await sio.emit("error", {"msg": WAKE_MODELS_MISSING})
        await sio.emit("standby_state", {"enabled": False})
        print(f"[WAKE] {WAKE_MODELS_MISSING}", flush=True)
        return
    standby_armed = requested
    if audio_loop is not None:
        audio_loop.standby_enabled = standby_armed
        if not standby_armed and not audio_loop.capture_enabled:
            audio_loop._wake.reset()
    elif standby_armed:
        _start_wake_listener((data or {}).get("device_index"))
    else:
        _close_wake_listener()
        print("[WAKE] Standby microphone closed.", flush=True)
    await sio.emit("standby_state", {"enabled": standby_armed})

@sio.event
async def start_audio(sid, data=None):
    global audio_loop, loop_task
    
    if feature_flags.FACE_AUTHENTICATION and SETTINGS.get("face_auth_enabled", False):
        if authenticator and not authenticator.authenticated:
            print("Blocked start_audio: Not authenticated.")
            await sio.emit('error', {'msg': 'Authentication Required'})
            return

    print("Starting Audio Loop...")
    _close_wake_listener()
    
    device_index = None
    device_name = None
    if data:
        if 'device_index' in data:
            device_index = data['device_index']
        if 'device_name' in data:
            device_name = data['device_name']
            
    print(f"Using input device: Name='{device_name}', Index={device_index}")
    
    if audio_loop:
        if loop_task and (loop_task.done() or loop_task.cancelled()):
             print("Audio loop task appeared finished/cancelled. Clearing and restarting...")
             audio_loop = None
             loop_task = None
        else:
             print("Audio loop already running.", flush=True)
             if data and data.get('capture'):
                 ready = await _prepare_audio_mode(audio_loop)
                 audio_loop.browser_mic = False
                 audio_loop._capture_wanted = True
                 if ready:
                     audio_loop.capture_enabled = True
                     audio_loop.set_paused(False)
                     print("[SERVER] Microphone capture enabled on the running session.", flush=True)
                 else:
                     audio_loop.capture_enabled = False
                     audio_loop.set_paused(True)
                     print("[SERVER] Microphone stayed closed until an audio mode is ready.", flush=True)
             state = 'live' if audio_loop.session else 'connecting'
             await sio.emit('gemini_status', {'state': state, 'detail': ''})
             await sio.emit('status', {'msg': 'J.A.R.V.I.S. is already running'})
             return


    # Callback to send audio data to frontend
    def on_audio_data(data_bytes):
        asyncio.create_task(sio.emit('audio_data', {'levels': pcm_levels(bytes(data_bytes))}))

    def on_playback_clear():
        asyncio.create_task(sio.emit('playback_clear', {}))

    # Callback to send CAL data to frontend
    def on_cad_data(data):
        info = f"{len(data.get('vertices', []))} vertices" if 'vertices' in data else f"{len(data.get('data', ''))} bytes (STL)"
        print(f"Sending CAD data to frontend: {info}")
        asyncio.create_task(sio.emit('cad_data', data))

    # Callback to send Browser data to frontend
    def on_web_data(data):
        print(f"Sending Browser data to frontend: {len(data.get('log', ''))} chars logs")
        asyncio.create_task(sio.emit('browser_frame', data))
        
    # Callback to send Transcription data to frontend
    def on_transcription(data):
        # data = {"sender": "User"|"ADA", "text": "..."}
        asyncio.create_task(sio.emit('transcription', data))

    # Callback to send Confirmation Request to frontend
    def on_tool_confirmation(data):
        # data = {"id": "uuid", "tool": "tool_name", "args": {...}}
        print(f"Requesting confirmation for tool: {data.get('tool')}")
        asyncio.create_task(sio.emit('tool_confirmation_request', data))

    # Callback to send CAD status to frontend
    def on_cad_status(status):
        # status can be: 
        # - a string like "generating" (from ada.py handle_cad_request)
        # - a dict with {status, attempt, max_attempts, error} (from CadAgent)
        if isinstance(status, dict):
            print(f"Sending CAD Status: {status.get('status')} (attempt {status.get('attempt')}/{status.get('max_attempts')})")
            asyncio.create_task(sio.emit('cad_status', status))
        else:
            # Legacy: simple string
            print(f"Sending CAD Status: {status}")
            asyncio.create_task(sio.emit('cad_status', {'status': status}))

    # Callback to send CAD thoughts to frontend (streaming)
    def on_cad_thought(thought_text):
        asyncio.create_task(sio.emit('cad_thought', {'text': thought_text}))

    # Callback to send Project Update to frontend
    def on_project_update(project_name):
        print(f"Sending Project Update: {project_name}")
        asyncio.create_task(sio.emit('project_update', {'project': project_name}))

    # Callback to send Device Update to frontend
    def on_device_update(devices):
        # devices is a list of dicts
        print(f"Sending Kasa Device Update: {len(devices)} devices")
        asyncio.create_task(sio.emit('kasa_devices', devices))

    # Callback to send Error to frontend
    def on_error(msg):
        print(f"Sending Error to frontend: {msg}", flush=True)
        asyncio.create_task(sio.emit('error', {'msg': msg}))

    def on_session_state(state, detail=""):
        print(f"[SERVER] Gemini session state: {state}", flush=True)
        asyncio.create_task(_publish_session_state(state, detail))

    def on_audio_route(route):
        SETTINGS["audio_route"] = normalize_audio_route(route)
        save_settings()
        asyncio.create_task(sio.emit('settings', SETTINGS))

    def on_audio_mode(payload):
        _publish_from_loop('audio_mode', payload or {})

    def on_workstation(payload):
        asyncio.create_task(sio.emit('workstation_command', payload or {}))

    # Initialize ADA
    try:
        print(f"Initializing AudioLoop with device_index={device_index}")
        audio_loop = ada.AudioLoop(
            video_mode="none", 
            on_audio_data=on_audio_data,
            on_cad_data=on_cad_data,
            on_web_data=on_web_data,
            on_transcription=on_transcription,
            on_tool_confirmation=on_tool_confirmation,
            on_cad_status=on_cad_status,
            on_cad_thought=on_cad_thought,
            on_project_update=on_project_update,
            on_device_update=on_device_update,
            on_error=on_error,
            on_session_state=on_session_state,
            on_playback_clear=on_playback_clear,
            on_workstation=on_workstation,

            input_device_index=device_index,
            input_device_name=device_name,
            kasa_agent=kasa_agent,
            blender_agent=lab_blender_agent,
            print_agent=lab_print_agent,
        )
        print("AudioLoop initialized successfully.")

        # Apply current permissions
        audio_loop.update_permissions(SETTINGS["tool_permissions"])
        audio_loop.on_audio_route = on_audio_route
        audio_loop.on_audio_mode = on_audio_mode
        audio_loop.on_blender_state = lambda payload: asyncio.create_task(sio.emit("blender_state", payload))
        audio_loop.on_print_state = lambda payload: asyncio.create_task(sio.emit("print_state", payload))
        audio_loop.print_agent = lab_print_agent
        lab_blender_agent.on_cad_data = on_cad_data
        await sio.emit("blender_state", {"authorized": bool(lab_blender_agent.enabled)})
        await sio.emit("print_state", {"authorized": bool(lab_print_agent.enabled)})
        await sio.emit("printer_dashboard", lab_print_agent.dashboard())

        def on_vision(payload):
            asyncio.create_task(sio.emit('vision_state', payload))

        audio_loop.on_vision = on_vision

        def on_screen(payload):
            asyncio.create_task(sio.emit('screen_state', payload))

        audio_loop.on_screen = on_screen

        def on_control(payload):
            asyncio.create_task(sio.emit('control_state', payload))

        audio_loop.on_control = on_control

        def on_website(payload):
            asyncio.create_task(sio.emit('website_state', payload))

        audio_loop.on_website = on_website

        def on_workflow(payload):
            asyncio.create_task(sio.emit('workflow_state', payload))

        audio_loop.on_workflow = on_workflow

        _bind_code_publish()
        await sio.emit("code_state", lab_code_session.public_state())

        def on_pointer(payload):
            asyncio.create_task(sio.emit('pointer_state', payload))

        audio_loop.on_pointer = on_pointer
        _bind_loop_standby(audio_loop)
        if pending_wake_ack:
            audio_loop.pending_ack = True
        audio_loop.set_audio_route(SETTINGS.get("audio_route"))
        capture = bool(data and data.get('capture'))
        audio_loop._capture_wanted = capture
        ready = True
        if capture or standby_armed:
            ready = await _prepare_audio_mode(audio_loop)
        audio_loop.browser_mic = False
        if capture and ready:
            audio_loop.capture_enabled = True
            audio_loop.set_paused(False)
        else:
            audio_loop.capture_enabled = False
            audio_loop.set_paused(True)
            if capture and not ready:
                print("[SERVER] Microphone stayed closed until an audio mode is ready.", flush=True)
        print(f"[SERVER] Audio task started. capture_enabled={audio_loop.capture_enabled}. Python owns the microphone.", flush=True)
        if audio_loop.capture_enabled:
            print("Conversation mode started. Microphone capture enabled.")
        else:
            print("Session started with the microphone closed.")

        print("Creating asyncio task for AudioLoop.run()")
        print("Gemini session starts with that task. Microphone state does not open it.")
        loop_task = asyncio.create_task(audio_loop.run())
        
        # Add a done callback to catch silent failures in the loop
        def handle_loop_exit(task):
            try:
                task.result()
            except asyncio.CancelledError:
                print("Audio Loop Cancelled", flush=True)
            except Exception as e:
                message = public_error(e)
                print(f"Audio Loop Crashed: {message}", flush=True)
                asyncio.create_task(sio.emit('gemini_status', {'state': 'failed', 'detail': message}))
                asyncio.create_task(sio.emit('error', {'msg': message}))
        
        loop_task.add_done_callback(handle_loop_exit)
        
        print("Emitting 'J.A.R.V.I.S. is starting'", flush=True)
        await sio.emit('status', {'msg': 'J.A.R.V.I.S. is starting'})
        await sio.emit('gemini_status', {'state': 'connecting', 'detail': ''})

        if feature_flags.PRINTER_CONTROLS:
            saved_printers = SETTINGS.get("printers", [])
            if saved_printers and audio_loop.printer_agent:
                print(f"[SERVER] Loading {len(saved_printers)} saved printers...")
                for p in saved_printers:
                    audio_loop.printer_agent.add_printer_manually(
                        name=p.get("name", p["host"]),
                        host=p["host"],
                        port=p.get("port", 80),
                        printer_type=p.get("type", "moonraker"),
                        camera_url=p.get("camera_url")
                    )
            asyncio.create_task(monitor_printers_loop())
        else:
            print("[SERVER] Printer controls are disabled for this phase.")
        
    except Exception as e:
        print(f"CRITICAL ERROR STARTING ADA: {e}")
        import traceback
        traceback.print_exc()
        await sio.emit('error', {'msg': f"Failed to start: {str(e)}"})
        audio_loop = None # Ensure we can try again


async def monitor_printers_loop():
    """Background task to query printer status periodically."""
    print("[SERVER] Starting Printer Monitor Loop")
    while audio_loop and audio_loop.printer_agent:
        try:
            agent = audio_loop.printer_agent
            if not agent.printers:
                await asyncio.sleep(5)
                continue
                
            tasks = []
            for host, printer in agent.printers.items():
                if printer.printer_type.value != "unknown":
                    tasks.append(agent.get_print_status(host))
            
            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for res in results:
                    if isinstance(res, Exception):
                        pass # Ignore errors for now
                    elif res:
                        # res is PrintStatus object
                        await sio.emit('print_status_update', res.to_dict())
                        
        except asyncio.CancelledError:
            print("[SERVER] Printer Monitor Cancelled")
            break
        except Exception as e:
            print(f"[SERVER] Monitor Loop Error: {e}")
            
        await asyncio.sleep(2) # Update every 2 seconds for responsiveness

@sio.event
async def stop_audio(sid):
    global audio_loop
    if audio_loop:
        audio_loop.stop() 
        print("Stopping Audio Loop", flush=True)
        audio_loop = None
        await sio.emit('status', {'msg': 'J.A.R.V.I.S. has stopped'})
        await sio.emit('gemini_status', {'state': 'closed', 'detail': ''})
    if standby_armed:
        _start_wake_listener(None)

@sio.event
async def pause_audio(sid):
    global audio_loop
    if audio_loop:
        audio_loop.browser_mic = False
        audio_loop.capture_enabled = False
        audio_loop._capture_wanted = False
        audio_loop.set_paused(True)
        audio_loop.clear_pending_frame()
        print("[SERVER] Conversation paused. Standby keeps a local microphone only while it is armed.", flush=True)
        await sio.emit('status', {'msg': 'Audio Paused'})

@sio.event
async def resume_audio(sid, data=None):
    global audio_loop
    if audio_loop:
        audio_loop.browser_mic = False
        audio_loop._capture_wanted = True
        ready = await _prepare_audio_mode(audio_loop)
        if ready:
            audio_loop.capture_enabled = True
            audio_loop.set_paused(False)
            print("[SERVER] Audio Resumed. Python will open the microphone. Chromium capture is not used.", flush=True)
        else:
            audio_loop.capture_enabled = False
            audio_loop.set_paused(True)
            print("[SERVER] Microphone stayed closed until an audio mode is ready.", flush=True)
            await sio.emit('status', {'msg': 'Microphone is waiting for an audio mode'})
            return
        state = 'live' if audio_loop.session else 'connecting'
        await sio.emit('gemini_status', {'state': state, 'detail': ''})
        await sio.emit('status', {'msg': 'Audio Resumed'})
    else:
        print("Resume ignored: Gemini task is not running.", flush=True)
        await sio.emit('gemini_status', {'state': 'idle', 'detail': ''})
        await sio.emit('error', {'msg': 'Gemini is not connected. Press power and wait for CLOUD LIVE.'})

@sio.event
async def retry_audio_mode(sid):
    global audio_loop
    SETTINGS["audio_route"] = "macos_voice_processing"
    if audio_loop:
        audio_loop.set_audio_route("macos_voice_processing")
        ready = await _prepare_audio_mode(audio_loop, force=True)
        if ready and audio_loop._capture_wanted:
            audio_loop.capture_enabled = True
            audio_loop.set_paused(False)
            print("[SERVER] Echo Cancellation retry succeeded. Microphone capture is active.", flush=True)
        elif not ready:
            audio_loop.capture_enabled = False
            audio_loop.set_paused(True)
    else:
        error = await _selftest_echo_cancellation()
        if error:
            await _publish_audio_mode("failed", "macos_voice_processing", error)
        else:
            await _publish_audio_mode("ready", "macos_voice_processing")
    save_settings()
    await sio.emit("settings", SETTINGS)

@sio.event
async def use_standard_audio(sid):
    global audio_loop
    SETTINGS["audio_route"] = "standard"
    if audio_loop:
        audio_loop.set_audio_route("standard")
        if audio_loop._capture_wanted:
            audio_loop.capture_enabled = True
            audio_loop.set_paused(False)
    save_settings()
    print("[SERVER] Standard Audio was chosen after Echo Cancellation did not start.", flush=True)
    await _publish_audio_mode("ready", "standard")
    await sio.emit("settings", SETTINGS)

@sio.event
async def mic_audio(sid, data):
    if not audio_loop or not audio_loop.browser_mic:
        return
    if not should_send_microphone_audio(audio_loop.capture_enabled, audio_loop.paused):
        return
    if not isinstance(data, dict):
        return
    pcm = data.get('pcm')
    if not isinstance(pcm, (bytes, bytearray)) or len(pcm) > 32000:
        return
    try:
        sample_rate = int(data.get('sample_rate') or 16000)
        channels = int(data.get('channels') or 1)
    except (TypeError, ValueError):
        return
    if sample_rate < 8000 or sample_rate > 96000 or channels not in (1, 2):
        return
    await audio_loop.accept_browser_microphone(bytes(pcm), sample_rate, channels)

@sio.event
async def confirm_tool(sid, data):
    request_id = data.get('id')
    confirmed = data.get('confirmed', False)
    source = data.get('source', 'ui')
    if source not in ('ui', 'voice'):
        print("[SERVER] Rejected a confirmation that did not come from the user interface or voice phrase.")
        return
    if source == 'voice' and not is_voice_confirmation(data.get('phrase', '')):
        print("[SERVER] Rejected a voice confirmation that was not the exact phrase.")
        return

    if request_id in pending_web_prompts:
        pending_web_prompts.pop(request_id, None)
        await sio.emit('status', {'msg': 'The legacy browser agent is unavailable. Use the isolated JARVIS browser.'})
        return

    print(f"[SERVER DEBUG] Received confirmation response for {request_id}: {confirmed} via {source}")
    if audio_loop:
        audio_loop.resolve_tool_confirmation(request_id, confirmed)
    else:
        print("Audio loop not active, cannot resolve confirmation.")

@sio.event
async def shutdown(sid, data=None):
    """Gracefully shutdown the server when the application closes."""
    global audio_loop, loop_task, authenticator
    
    print("[SERVER] ========================================")
    print("[SERVER] SHUTDOWN SIGNAL RECEIVED FROM FRONTEND")
    print("[SERVER] ========================================")
    
    # Stop audio loop
    if audio_loop:
        print("[SERVER] Stopping Audio Loop...")
        audio_loop.stop()
        audio_loop = None
    
    # Cancel the loop task if running
    if loop_task and not loop_task.done():
        print("[SERVER] Cancelling loop task...")
        loop_task.cancel()
        loop_task = None
    
    # Stop authenticator if running
    if authenticator:
        print("[SERVER] Stopping Authenticator...")
        authenticator.stop()
    
    print("[SERVER] Graceful shutdown complete. Terminating process...")
    
    # Force exit immediately - os._exit bypasses cleanup but ensures termination
    os._exit(0)

@sio.event
async def user_input(sid, data):
    text = data.get('text')
    print(f"[SERVER DEBUG] User input received ({len(text or '')} characters).", flush=True)
    
    if not audio_loop or not audio_loop.session:
        print("[SERVER DEBUG] [Error] Gemini session is not live. Text was not sent.", flush=True)
        await sio.emit('gemini_status', {'state': 'connecting' if audio_loop else 'idle', 'detail': ''})
        await sio.emit('error', {'msg': 'Gemini is not connected. Text was not sent.'})
        return

    if text:
        print("[SERVER DEBUG] Sending text turn to Gemini.", flush=True)
        
        # Log User Input to Project History and the permanent memory transcript.
        notice = None
        if audio_loop and audio_loop.project_manager:
            notice = audio_loop.project_manager.log_chat("User", text)
        if notice and notice.get("blocked"):
            await sio.emit('error', {'msg': 'A secret was removed before that message was saved. It was not sent to Gemini.'})
            return
        memory_store = get_store()
        memory_context = ""
        if memory_store.retrieve(text) or is_memory_question(text):
            memory_context = memory_store.authoritative_recall(text)
        if memory_context:
            try:
                await audio_loop.session.send(input=memory_context, end_of_turn=False)
            except Exception as exc:
                print(f"[SERVER DEBUG] Memory context was not sent: {public_error(exc)}", flush=True)

        try:
            if await audio_loop.send_typed_vision(text):
                print("[SERVER DEBUG] Typed vision turn sent.", flush=True)
                return
        except Exception as exc:
            print(f"[SERVER DEBUG] Vision turn failed: {public_error(exc)}", flush=True)

        try:
            await audio_loop.session.send(input=text, end_of_turn=True)
        except Exception as exc:
            message = public_error(exc)
            print(f"[SERVER DEBUG] Text turn failed: {message}", flush=True)
            await sio.emit('gemini_status', {'state': 'failed', 'detail': message})
            await sio.emit('error', {'msg': message})
            return
        print("[SERVER DEBUG] Text turn sent.", flush=True)

import json
from datetime import datetime
from pathlib import Path

# ... (imports)

@sio.event
async def video_frame(sid, data):
    # Continuous uploads are not forwarded. A look command requests one frame.
    return

@sio.event
async def vision_frame(sid, data):
    if not audio_loop:
        return
    payload = data or {}
    if not isinstance(payload, dict):
        payload = {"image": payload}
    generation = payload.get('generation') or 0
    failed = bool(payload.get("failed"))
    raw = payload.get("image")
    incoming = len(raw) if isinstance(raw, (str, bytes, bytearray)) else 0
    image = None if failed else decode_camera_jpeg(raw)
    if image is None:
        failed = True
    if __debug__:
        print(
            f"[VISION] t={time.time():.3f} id={generation} stage=socket failed={int(failed)} bytes={0 if failed else len(image)} incoming={incoming}",
            flush=True,
        )
    await audio_loop.receive_vision_frame(image or b"", generation, failed=failed)

@sio.event
async def vision_authorized(sid, data=None):
    # The camera button sends this with no payload. A required argument makes
    # socket.io reject the event, so the backend never learns the preview is open.
    if __debug__:
        print(f"[VISION] t={time.time():.3f} id=0 stage=authorize-event", flush=True)
    if not audio_loop:
        if __debug__:
            print("[VISION] t={:.3f} id=0 stage=authorize-event skipped=no-session".format(time.time()), flush=True)
        return
    await audio_loop.grant_vision()

@sio.event
async def vision_preview(sid, data=None):
    active = bool((data or {}).get("active")) if isinstance(data, dict) else False
    if __debug__:
        print(f"[VISION] t={time.time():.3f} id=0 stage=preview active={int(active)}", flush=True)
    if not audio_loop:
        return
    audio_loop.vision.set_preview(active)

@sio.event
async def vision_analyze(sid, data=None):
    """One authorized frame. Spoken looks call this same analyze_frame method."""
    if __debug__:
        print(f"[VISION] t={time.time():.3f} id=0 stage=analyze-click", flush=True)
    if not audio_loop or not audio_loop.session:
        if __debug__:
            print(f"[VISION] t={time.time():.3f} id=0 stage=analyze-click skipped=not-live", flush=True)
        return
    question = ""
    if isinstance(data, dict):
        question = data.get("question") or ""
    await audio_loop.analyze_frame(question or "What is visible in the camera frame?", source="button")

if __debug__:
    print("[VISION] handler loaded. Spoken looks use analyze_current_camera and the browser preview. The OpenCV camera flag stays off.", flush=True)

@sio.event
async def screen_frame(sid, data=None):
    if not audio_loop:
        return
    payload = data or {}
    if not isinstance(payload, dict):
        payload = {"image": payload}
    generation = payload.get("generation") or 0
    failed = bool(payload.get("failed"))
    raw = payload.get("image")
    image = None if failed else decode_camera_jpeg(raw)
    if image is None:
        failed = True
    if __debug__:
        print(
            f"[SCREEN] t={time.time():.3f} stage=socket failed={int(failed)} bytes={0 if failed else len(image)}",
            flush=True,
        )
    await audio_loop.receive_screen_frame(image or b"", generation, failed=failed)

@sio.event
async def screen_authorized(sid, data=None):
    if __debug__:
        print(f"[SCREEN] t={time.time():.3f} stage=authorize-event", flush=True)
    if not audio_loop:
        return
    await audio_loop.grant_screen()

@sio.event
async def screen_stop(sid, data=None):
    if not audio_loop:
        return
    await audio_loop.revoke_screen_access()

def blender_engine():
    return lab_blender_agent


@sio.event
async def blender_authorized(sid, data=None):
    engine = blender_engine()
    engine.grant()
    print(
        f"[BLENDER] authorize event enabled={int(engine.enabled)} loop={int(bool(audio_loop))}",
        flush=True,
    )
    await sio.emit("blender_state", {"authorized": True, "reason": "granted"})


@sio.event
async def blender_revoke(sid, data=None):
    engine = blender_engine()
    engine.revoke()
    print("[BLENDER] revoke event. Blender control is off.", flush=True)
    await sio.emit("blender_state", {"authorized": False, "reason": "revoked"})


@sio.event
async def print_authorized(sid, data=None):
    lab_print_agent.grant()
    if audio_loop:
        audio_loop.print_agent = lab_print_agent
        audio_loop.grant_print()
    print(f"[PRINT] authorize event enabled={int(lab_print_agent.enabled)}", flush=True)
    await sio.emit("print_state", {"authorized": True, "reason": "granted"})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def code_authorized(sid, data=None):
    lab_code_session.grant()
    if audio_loop:
        audio_loop.code_session = lab_code_session
        audio_loop.grant_code()
    print("[CODE] authorize event. Coding access is on.", flush=True)
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_revoke(sid, data=None):
    lab_code_session.revoke()
    if audio_loop:
        audio_loop.revoke_code()
    print("[CODE] revoke event. Coding access is off.", flush=True)
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_write_authorized(sid, data=None):
    lab_code_session.grant_write()
    if audio_loop:
        audio_loop.code_session = lab_code_session
        audio_loop.grant_code_write()
    print("[CODE] write authorize event. Code writing is on.", flush=True)
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_write_revoke(sid, data=None):
    lab_code_session.revoke_write()
    if audio_loop:
        audio_loop.revoke_code_write()
    print("[CODE] write revoke event. Code writing is off.", flush=True)
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_run_authorized(sid, data=None):
    lab_code_session.grant_run()
    if audio_loop:
        audio_loop.code_session = lab_code_session
        audio_loop.grant_code_run()
    print("[RUN] authorize event. Code execution is on.", flush=True)
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_run_revoke(sid, data=None):
    lab_code_session.revoke_run()
    if audio_loop:
        audio_loop.revoke_code_run()
    print("[RUN] revoke event. Code execution is off.", flush=True)
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_run_approve(sid, data=None):
    payload = data or {}
    lab_code_session.approve_run(str(payload.get("id") or ""), str(payload.get("digest") or ""))
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_run_reject(sid, data=None):
    payload = data or {}
    lab_code_session.reject_run(str(payload.get("id") or ""))
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_run_stop(sid, data=None):
    lab_code_session.stop_run()
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_run_clear(sid, data=None):
    lab_code_session.clear_run_output()
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_test_inspect(sid, data=None):
    lab_code_session.test_inspect_project()
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_change_approve(sid, data=None):
    payload = data or {}
    lab_code_session.approve(str(payload.get("id") or ""), str(payload.get("digest") or ""))
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_change_reject(sid, data=None):
    payload = data or {}
    lab_code_session.reject(str(payload.get("id") or ""))
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_change_undo(sid, data=None):
    payload = data or {}
    lab_code_session.undo(str(payload.get("id") or ""))
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_project_selected(sid, data=None):
    payload = data or {}
    if payload.get("cancelled") or not payload.get("path"):
        lab_code_session.finish_select("", cancelled=True)
        await sio.emit("code_state", lab_code_session.public_state())
        return
    if lab_code_session._select_future is not None:
        lab_code_session.finish_select(str(payload.get("path") or ""))
    else:
        lab_code_session.open_project(str(payload.get("path") or ""))
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_close(sid, data=None):
    lab_code_session.close_project()
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def code_cancel(sid, data=None):
    lab_code_session.cancel()
    await sio.emit("code_state", lab_code_session.public_state())


@sio.event
async def print_revoke(sid, data=None):
    lab_print_agent.revoke()
    if audio_loop:
        audio_loop.revoke_print()
    print("[PRINT] revoke event. Print control is off.", flush=True)
    await sio.emit("print_state", {"authorized": False, "reason": "revoked"})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


def _ensure_printer_dashboard_loop():
    global _printer_dashboard_task
    if _printer_dashboard_task and not _printer_dashboard_task.done():
        return
    _printer_dashboard_task = asyncio.create_task(_printer_dashboard_loop())


async def _printer_dashboard_loop():
    while True:
        await asyncio.sleep(2)
        if lab_print_agent.lan.connected:
            await asyncio.to_thread(lab_print_agent.lan.request_status)
        if lab_print_agent.lan.connected or lab_print_agent.lan.reconnecting:
            await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def save_printer_credentials(sid, data=None):
    payload = data or {}
    try:
        lab_print_agent.save_printer_credentials(
            payload.get("host"),
            payload.get("serial"),
            payload.get("access_code"),
        )
    except CredentialError as exc:
        await sio.emit("error", {"msg": str(exc)})
        await sio.emit("printer_dashboard", lab_print_agent.dashboard(), room=sid)
        return
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())
    await sio.emit("status", {"msg": "Printer connection details saved locally. The printer was not contacted."})


@sio.event
async def printer_connect_authorized(sid, data=None):
    lab_print_agent.approve_connect()
    started = await asyncio.to_thread(lab_print_agent.connect_printer)
    if not started:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "The printer was not contacted."})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def printer_disconnect(sid, data=None):
    lab_print_agent.disconnect_printer()
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def get_printer_dashboard(sid, data=None):
    if lab_print_agent.lan.connected:
        await asyncio.to_thread(lab_print_agent.refresh_status)
    await sio.emit("printer_dashboard", lab_print_agent.dashboard(), room=sid)


@sio.event
async def slice_model(sid, data=None):
    payload = data or {}
    if not lab_print_agent.enabled:
        await sio.emit("error", {"msg": "Print control is off. Enable PRINT first."})
        return
    name = payload.get("name") or "StarkCube.stl"
    nozzle = payload.get("nozzle") or "0.4"
    material = payload.get("material") or "PLA"
    colour = payload.get("colour") or payload.get("color")
    result = await asyncio.to_thread(lab_print_agent.slice_model, name, nozzle, material, colour)
    if not result:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "Slicing failed."})
        await sio.emit("printer_dashboard", lab_print_agent.dashboard())
        return
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())
    await sio.emit("status", {"msg": f"Sliced {name}. No print was started."})


@sio.event
async def prepare_print(sid, data=None):
    if not lab_print_agent.enabled:
        await sio.emit("error", {"msg": "Print control is off. Enable PRINT first."})
        return
    payload = data or {}
    prepared = await asyncio.to_thread(
        lab_print_agent.prepare_print,
        payload.get("material") or "PLA",
        payload.get("colour") or payload.get("color"),
        payload.get("slot"),
    )
    if not prepared:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "The print could not be prepared."})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def print_start_authorized(sid, data=None):
    if not lab_print_agent.enabled:
        await sio.emit("error", {"msg": "Print control is off. Enable PRINT first."})
        return
    lab_print_agent.approve_start()
    started = await asyncio.to_thread(lab_print_agent.start_print)
    if not started:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "A print was not started."})
    elif started.get("connect_handoff"):
        await sio.emit("bambu_connect_handoff", started["connect_handoff"])
        await sio.emit("status", {"msg": spoken_connect_handoff(started["connect_handoff"], snapshot=lab_print_agent.dashboard())})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def print_pause(sid, data=None):
    if not lab_print_agent.enabled:
        await sio.emit("error", {"msg": "Print control is off. Enable PRINT first."})
        return
    paused = lab_print_agent.pause_print()
    if not paused:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "Bambu Connect was not opened. The printer was not paused."})
    else:
        await sio.emit("bambu_connect_handoff", paused)
        await sio.emit("status", {"msg": spoken_connect_handoff(paused, snapshot=lab_print_agent.dashboard())})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def print_resume(sid, data=None):
    if not lab_print_agent.enabled:
        await sio.emit("error", {"msg": "Print control is off. Enable PRINT first."})
        return
    resumed = lab_print_agent.resume_print()
    if not resumed:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "Bambu Connect was not opened. The printer was not resumed."})
    else:
        await sio.emit("bambu_connect_handoff", resumed)
        await sio.emit("status", {"msg": spoken_connect_handoff(resumed, snapshot=lab_print_agent.dashboard())})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def print_stop(sid, data=None):
    if not lab_print_agent.enabled:
        await sio.emit("error", {"msg": "Print control is off. Enable PRINT first."})
        return
    stopped = lab_print_agent.cancel_print()
    if not stopped:
        await sio.emit("error", {"msg": lab_print_agent.last_error or "Bambu Connect was not opened. The printer was not stopped."})
    else:
        await sio.emit("bambu_connect_handoff", stopped)
        await sio.emit("status", {"msg": spoken_connect_handoff(stopped, snapshot=lab_print_agent.dashboard())})
    await sio.emit("printer_dashboard", lab_print_agent.dashboard())


@sio.event
async def control_authorized(sid, data=None):
    if not audio_loop:
        return
    payload = data if isinstance(data, dict) else {}
    generation = payload.get("generation")
    manual = bool(payload.get("manual"))
    await audio_loop.grant_control(generation, manual=manual, epoch=payload.get("epoch"))

@sio.event
async def website_disconnect(sid, data=None):
    if not audio_loop:
        return
    payload = data if isinstance(data, dict) else {}
    message = await audio_loop.disconnect_websites(str(payload.get("site") or ""))
    await sio.emit("status", {"msg": message})

@sio.event
async def website_login_complete(sid, data=None):
    if not audio_loop:
        return
    payload = data if isinstance(data, dict) else {}
    message = await audio_loop.complete_website_login(str(payload.get("site") or ""))
    await sio.emit("status", {"msg": message})

@sio.event
async def workflow_cancel(sid, data=None):
    if not audio_loop:
        return
    message = await audio_loop.cancel_workflow()
    await sio.emit("status", {"msg": message})

@sio.event
async def pointer_authorized(sid, data=None):
    if not audio_loop:
        return
    payload = data if isinstance(data, dict) else {}
    await audio_loop.grant_pointer(payload.get("generation"), manual=bool(payload.get("manual")), epoch=payload.get("epoch"))

@sio.event
async def pointer_denied(sid, data=None):
    if not audio_loop:
        return
    payload = data if isinstance(data, dict) else {}
    await audio_loop.deny_pointer(payload.get("generation"))

@sio.event
async def revoke_folder(sid, data=None):
    if not audio_loop:
        return
    alias = ""
    if isinstance(data, dict):
        alias = data.get("folder") or data.get("alias") or ""
    removed = audio_loop.folders.revoke(str(alias))
    if removed:
        try:
            from file_access import alias_memory_text
            if removed.get("memory_id"):
                get_store().forget_by_id(int(removed["memory_id"]))
            else:
                get_store().forget_exact(alias_memory_text(removed["label"]))
        except Exception as exc:
            print(f"[CONTROL] Folder memory was not removed: {public_error(exc)}", flush=True)
    audio_loop._emit_folders()

@sio.event
async def get_folders(sid, data=None):
    if audio_loop:
        audio_loop._emit_folders()

@sio.event
async def control_denied(sid, data=None):
    if not audio_loop:
        return
    payload = data if isinstance(data, dict) else {}
    await audio_loop.deny_control(payload.get("generation"))

@sio.event
async def vision_stop(sid):
    if not audio_loop:
        return
    audio_loop._cancel_camera_followup()
    audio_loop.vision.stop()
    audio_loop._latest_image_payload = None
    audio_loop._cancel_vision_waiters()
    audio_loop._emit_vision(command="stop")
    if audio_loop.session:
        await audio_loop._vision_turn(STOPPED, replace_audio=True)

@sio.event
async def save_memory(sid, data):
    try:
        messages = data.get('messages', [])
        if not messages:
            print("No messages to save.")
            return

        # Ensure directory exists
        memory_dir = memory_files_dir()
        memory_dir.mkdir(exist_ok=True)

        provided_name = data.get('filename')
        if provided_name:
            if not str(provided_name).endswith('.txt'):
                provided_name = f"{provided_name}.txt"
            filename = confine(memory_dir, Path(str(provided_name)).name)
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = confine(memory_dir, f"memory_{timestamp}.txt")

        fd = open_nofollow(filename, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            for msg in messages:
                sender = msg.get('sender', 'Unknown')
                text, _blocked = redact_secrets(msg.get('text', ''))
                handle.write(f"{sender}: {text}\n")
        print(f"Conversation saved to {filename}")
        await sio.emit('status', {'msg': 'Memory Saved Successfully'})

    except (PathAccessError, OSError, Exception) as e:
        print(f"Error saving memory: {e}")
        await sio.emit('error', {'msg': f"Failed to save memory: {str(e)}"})

@sio.event
async def upload_memory(sid, data):
    """Save a memory locally. It is not sent to Gemini until the user approves it."""
    try:
        memory_text = (data or {}).get('memory', '')
        filename = (data or {}).get('filename') or 'uploaded_memory.txt'
        if not memory_text:
            await sio.emit('error', {'msg': "No memory data provided."})
            return
        if contains_secret(memory_text):
            await sio.emit('error', {'msg': "That memory contains a secret and was not stored."})
            return
        if is_private_file(filename):
            await sio.emit('error', {'msg': "That file looks private and was not stored."})
            return
        saved = write_memory_file(MEMORY_DIR, filename, memory_text)
        get_store().import_legacy(MEMORY_DIR)
        await sio.emit('memory_state', _memory_state())
        await sio.emit('status', {'msg': f"Saved local memory {saved}. It is not shared until you approve it."})
    except Exception as exc:
        print(f"Error saving memory: {exc}")
        await sio.emit('error', {'msg': f"Failed to save memory: {exc}"})

@sio.event
async def list_memories(sid):
    await sio.emit('memory_state', _memory_state())

@sio.event
async def delete_memory(sid, data):
    try:
        target = (data or {}).get('name')
        kind = (data or {}).get('kind', 'file')
        if kind == 'chat':
            if audio_loop and audio_loop.project_manager:
                chat_file = confine(audio_loop.project_manager.get_current_project_path(), "chat_history.jsonl")
                if chat_file.is_file() and not chat_file.is_symlink():
                    chat_file.unlink()
            await sio.emit('status', {'msg': 'Current chat log deleted from this computer.'})
        else:
            delete_memory_file(MEMORY_DIR, target)
            await sio.emit('status', {'msg': 'Memory file deleted from this computer.'})
        await sio.emit('memory_state', _memory_state())
    except Exception as exc:
        await sio.emit('error', {'msg': f"Could not delete memory: {exc}"})

@sio.event
async def set_memory_sharing(sid, data):
    enabled = bool((data or {}).get('enabled', False))
    set_share_enabled(MEMORY_DIR, enabled)
    get_store().set_share_enabled(enabled)
    SETTINGS["share_memories_with_gemini"] = enabled
    save_settings()
    await sio.emit('memory_state', _memory_state())

@sio.event
async def approve_memory(sid, data):
    try:
        set_approval(MEMORY_DIR, (data or {}).get('name', ''), bool((data or {}).get('approved', False)))
        await sio.emit('memory_state', _memory_state())
    except Exception as exc:
        await sio.emit('error', {'msg': f"Could not update memory approval: {exc}"})

@sio.event
async def share_approved_memories(sid):
    if not get_store().startup_context() and not approved_memory_prompt(MEMORY_DIR):
        await sio.emit('error', {'msg': 'No approved memories are marked for sharing.'})
        return
    if not audio_loop or not audio_loop.session:
        await sio.emit('error', {'msg': 'Start a conversation before sharing memories.'})
        return
    await sio.emit('status', {'msg': 'Approved memories will be read from this computer when you ask.'})

@sio.event
async def clear_camera_frame(sid):
    if audio_loop:
        audio_loop.clear_pending_frame()

@sio.event
async def cancel_web_agent(sid):
    if audio_loop and audio_loop.web_agent:
        audio_loop.web_agent.request_cancel()
        await sio.emit('status', {'msg': 'Stopping the browser agent.'})

def _memory_state():
    chat = []
    if audio_loop and audio_loop.project_manager:
        chat = audio_loop.project_manager.get_recent_chat_history(limit=30)
    index = load_index(MEMORY_DIR)
    state = get_store().snapshot()
    state["files"] = list_memory_files(MEMORY_DIR)
    state["chat"] = chat
    state["share_enabled"] = bool(index["share_enabled"] or state["share_enabled"])
    return state

def _memory_result(result):
    return {"ok": result.get("ok", False), "message": result.get("message", ""), "copies": result.get("copies")}

@sio.event
async def memory_search(sid, data):
    data = data or {}
    state = get_store().snapshot(
        query=data.get("query", ""),
        kind=data.get("kind") or None,
        status=data.get("status") or None,
    )
    await sio.emit("memory_state", {**_memory_state(), "memories": state["memories"]})

@sio.event
async def memory_edit(sid, data):
    try:
        get_store().edit(int((data or {}).get("id")), (data or {}).get("content", ""), (data or {}).get("kind"))
        await sio.emit("memory_state", _memory_state())
        await sio.emit("status", {"msg": "Memory updated."})
    except Exception as exc:
        await sio.emit("error", {"msg": str(exc)})

@sio.event
async def memory_forget(sid, data):
    result = get_store().forget_by_id(int((data or {}).get("id")))
    await sio.emit("memory_notice", _memory_result(result))
    await sio.emit("memory_state", _memory_state())

@sio.event
async def memory_delete_item(sid, data):
    result = get_store().delete_by_id(int((data or {}).get("id")))
    await sio.emit("memory_notice", _memory_result(result))
    await sio.emit("memory_state", _memory_state())

@sio.event
async def memory_approve_item(sid, data):
    get_store().set_approval(int((data or {}).get("id")), bool((data or {}).get("approved")))
    await sio.emit("memory_state", _memory_state())

@sio.event
async def memory_category(sid, data):
    try:
        data = data or {}
        if "is_private" in data:
            get_store().set_category_private(data.get("name", ""), bool(data.get("is_private")))
        if "share_approved" in data:
            get_store().set_category_share(data.get("name", ""), bool(data.get("share_approved")))
        await sio.emit("memory_state", _memory_state())
    except Exception as exc:
        await sio.emit("error", {"msg": str(exc)})

@sio.event
async def set_auto_memory(sid, data):
    get_store().set_auto_collect(bool((data or {}).get("enabled")))
    await sio.emit("memory_state", _memory_state())

@sio.event
async def memory_accept(sid, data):
    get_store().accept_suggestion(int((data or {}).get("id")))
    await sio.emit("memory_state", _memory_state())

@sio.event
async def memory_dismiss(sid, data):
    get_store().dismiss_suggestion(int((data or {}).get("id")))
    await sio.emit("memory_state", _memory_state())

@sio.event
async def discover_kasa(sid):
    print(f"Received discover_kasa request")
    if not feature_flags.SMART_HOME_CONTROLS:
        await sio.emit('error', {'msg': 'Smart home controls are disabled in this phase.'})
        return
    try:
        devices = await kasa_agent.discover_devices()
        await sio.emit('kasa_devices', devices)
        await sio.emit('status', {'msg': f"Found {len(devices)} Kasa devices"})
        
        # Save to settings
        # devices is a list of full device info dicts. minimizing for storage.
        saved_devices = []
        for d in devices:
            saved_devices.append({
                "ip": d["ip"],
                "alias": d["alias"],
                "model": d["model"]
            })
        
        # Merge with existing to preserve any manual overrides? 
        # For now, just overwrite with latest scan result + previously known if we want to be fancy,
        # but user asked for "Any new devices that are scanned are added there".
        # A simple full persistence of current state is safest.
        SETTINGS["kasa_devices"] = saved_devices
        save_settings()
        print(f"[SERVER] Saved {len(saved_devices)} Kasa devices to settings.")
        
    except Exception as e:
        print(f"Error discovering kasa: {e}")
        await sio.emit('error', {'msg': f"Kasa Discovery Failed: {str(e)}"})

@sio.event
async def iterate_cad(sid, data):
    data = data or {}
    prompt = data.get('prompt')
    print(f"Received iterate_cad request: '{prompt}'")

    engine = cad_engine()
    if not engine:
        await sio.emit('error', {'msg': "CAD Agent not available"})
        return

    try:
        await sio.emit('status', {'msg': 'Updating CAD model...'})
        await sio.emit('cad_status', {'status': 'generating'})
        from cad_prompt import cad_params_from_args
        params = cad_params_from_args(data)
        print(f"iterate_cad arguments: prompt={prompt!r} params={params} instruction={data.get('instruction')!r}")
        result = await engine.iterate_prototype(
            prompt,
            instruction=data.get('instruction'),
            changes=data.get('changes'),
            params=params or None,
            model_id=data.get('model_id'),
            version=data.get('version'),
        )
        print(f"iterate_cad finished: {'ok' if result else engine.last_error}")
        if result:
            print(f"Sending updated CAD data: {len(result.get('data', ''))} bytes (STL)")
            await sio.emit('cad_data', result)
            await sio.emit('status', {'msg': 'CAD model updated'})
        else:
            await sio.emit('cad_status', {'status': 'failed', 'error': getattr(engine, 'last_error', None) or 'The CAD model could not be changed.'})
            await sio.emit('error', {'msg': 'Failed to update design'})
    except Exception as e:
        print(f"Error iterating CAD: {e}")
        await sio.emit('cad_status', {'status': 'failed', 'error': str(e)})
        await sio.emit('error', {'msg': f"Iteration Error: {str(e)}"})

@sio.event
async def generate_cad(sid, data):
    data = data or {}
    prompt = data.get('prompt')
    print(f"Received generate_cad request: '{prompt}'")

    engine = cad_engine()
    if not engine:
        await sio.emit('error', {'msg': "CAD Agent not available"})
        return

    try:
        await sio.emit('status', {'msg': 'Building CAD model...'})
        await sio.emit('cad_status', {'status': 'generating'})
        from cad_prompt import cad_params_from_args
        params = cad_params_from_args(data)
        print(f"generate_cad arguments: prompt={prompt!r} params={params} instruction={data.get('instruction')!r}")
        result = await engine.generate_prototype(
            prompt,
            instruction=data.get('instruction'),
            params=params or None,
        )
        if result:
            print(f"Sending newly generated CAD data: {len(result.get('data', ''))} bytes (STL)")
            await sio.emit('cad_data', result)
            await sio.emit('status', {'msg': 'CAD model ready'})
        else:
            await sio.emit('cad_status', {'status': 'failed', 'error': getattr(engine, 'last_error', None) or 'The CAD model could not be built.'})
            await sio.emit('error', {'msg': 'Failed to generate design'})
    except Exception as e:
        print(f"Error generating CAD: {e}")
        await sio.emit('cad_status', {'status': 'failed', 'error': str(e)})
        await sio.emit('error', {'msg': f"Generation Error: {str(e)}"})

@sio.event
async def export_cad(sid, data=None):
    engine = cad_engine()
    if not engine:
        await sio.emit('error', {'msg': "CAD Agent not available"})
        return
    exported = engine.export_current()
    if not exported:
        await sio.emit('error', {'msg': 'There is no current CAD model to export'})
        return
    payload = dict(exported)
    if audio_loop:
        internal = engine.store.root / "exports" / exported["name"]
        payload["downloads"] = await audio_loop.publish_model_export(internal)
    await sio.emit('cad_export', payload)
    await sio.emit('status', {'msg': f"Exported {exported['name']}"})

@sio.event
async def cad_show_version(sid, data):
    data = data or {}
    engine = cad_engine()
    if not engine:
        await sio.emit('error', {'msg': "CAD Agent not available"})
        return
    payload = engine.version_payload(data.get('model_id'), data.get('version'))
    if not payload:
        await sio.emit('error', {'msg': 'That CAD version could not be loaded'})
        return
    await sio.emit('cad_data', payload)

@sio.event
async def prompt_web_agent(sid, data):
    await sio.emit('error', {'msg': 'The legacy browser agent is unavailable. Use the isolated JARVIS browser.'})

@sio.event
async def discover_printers(sid):
    print("Received discover_printers request")
    if not feature_flags.PRINTER_CONTROLS:
        await sio.emit('error', {'msg': 'Printer controls are disabled in this phase.'})
        await sio.emit('printer_list', [])
        return

    # If audio_loop isn't ready yet, return saved printers from settings
    if not audio_loop or not audio_loop.printer_agent:
        saved_printers = SETTINGS.get("printers", [])
        if saved_printers:
            # Convert saved printers to the expected format
            printer_list = []
            for p in saved_printers:
                printer_list.append({
                    "name": p.get("name", p["host"]),
                    "host": p["host"],
                    "port": p.get("port", 80),
                    "printer_type": p.get("type", "unknown"),
                    "camera_url": p.get("camera_url")
                })
            print(f"[SERVER] Returning {len(printer_list)} saved printers (audio_loop not ready)")
            await sio.emit('printer_list', printer_list)
            return
        else:
            await sio.emit('printer_list', [])
            await sio.emit('status', {'msg': "Connect J.A.R.V.I.S. before printer discovery"})
            return
        
    try:
        printers = await audio_loop.printer_agent.discover_printers()
        await sio.emit('printer_list', printers)
        await sio.emit('status', {'msg': f"Found {len(printers)} printers"})
    except Exception as e:
        print(f"Error discovering printers: {e}")
        await sio.emit('error', {'msg': f"Printer Discovery Failed: {str(e)}"})

@sio.event
async def add_printer(sid, data):
    if not feature_flags.PRINTER_CONTROLS:
        await sio.emit('error', {'msg': 'Printer controls are disabled in this phase.'})
        return
    # data: { host: "192.168.1.50", name: "My Printer", type: "moonraker" }
    raw_host = data.get('host')
    name = data.get('name') or raw_host
    ptype = data.get('type', "moonraker")
    
    # Parse port if present
    if ":" in raw_host:
        host, port_str = raw_host.split(":")
        port = int(port_str)
    else:
        host = raw_host
        port = 80
    
    print(f"Received add_printer request: {host}:{port} ({ptype})")
    
    if not audio_loop or not audio_loop.printer_agent:
        await sio.emit('error', {'msg': "Printer Agent not available"})
        return
        
    try:
        # Add manually
        camera_url = data.get('camera_url')
        printer = audio_loop.printer_agent.add_printer_manually(name, host, port=port, printer_type=ptype, camera_url=camera_url)
        
        # Save to settings
        new_printer_config = {
            "name": name,
            "host": host,
            "port": port,
            "type": ptype,
            "camera_url": camera_url
        }
        
        # Check if already exists to avoid duplicates
        exists = False
        for p in SETTINGS.get("printers", []):
            if p["host"] == host and p["port"] == port:
                exists = True
                break
        
        if not exists:
            if "printers" not in SETTINGS:
                SETTINGS["printers"] = []
            SETTINGS["printers"].append(new_printer_config)
            save_settings()
            print(f"[SERVER] Saved printer {name} to settings.")
        
        # Probe to confirm/correct type
        print(f"Probing {host} to confirm type...")
        # Try port 7125 (Moonraker) and 4408 (Fluidd/K1) 
        ports_to_try = [80, 7125, 4408]
        
        actual_type = "unknown"
        for port in ports_to_try:
             found_type = await audio_loop.printer_agent._probe_printer_type(host, port)
             if found_type.value != "unknown":
                 actual_type = found_type
                 # Update port if different
                 if port != 80:
                     printer.port = port
                 break
        
        if actual_type != "unknown" and actual_type != printer.printer_type:
             printer.printer_type = actual_type
             print(f"Corrected type to {actual_type.value} on port {printer.port}")
             
        # Refresh list for everyone
        printers = [p.to_dict() for p in audio_loop.printer_agent.printers.values()]
        await sio.emit('printer_list', printers)
        await sio.emit('status', {'msg': f"Added printer: {name}"})
        
    except Exception as e:
        print(f"Error adding printer: {e}")
        await sio.emit('error', {'msg': f"Failed to add printer: {str(e)}"})

@sio.event
async def print_stl(sid, data):
    print(f"Received print_stl request: {data}")
    if not feature_flags.PRINTER_CONTROLS:
        await sio.emit('error', {'msg': 'Printer controls are disabled in this phase.'})
        return
    # data: { stl_path: "path/to.stl" | "current", printer: "name_or_ip", profile: "optional" }
    
    if not audio_loop or not audio_loop.printer_agent:
        await sio.emit('error', {'msg': "Printer Agent not available"})
        return
        
    try:
        stl_path = data.get('stl_path', 'current')
        printer_name = data.get('printer')
        profile = data.get('profile')
        
        if not printer_name:
             await sio.emit('error', {'msg': "No printer specified"})
             return
             
        await sio.emit('status', {'msg': f"Preparing print for {printer_name}..."})
        
        # Get current project path for resolution
        current_project_path = None
        if audio_loop and audio_loop.project_manager:
            current_project_path = str(audio_loop.project_manager.get_current_project_path())
            print(f"[SERVER DEBUG] Using project path: {current_project_path}")

        # Resolve STL path before slicing so we can preview it
        resolved_stl = audio_loop.printer_agent._resolve_file_path(stl_path, current_project_path)
        
        if resolved_stl and os.path.exists(resolved_stl):
            # Open the STL in the CAD module for preview
            try:
                import base64
                with open(resolved_stl, 'rb') as f:
                    stl_data = f.read()
                stl_b64 = base64.b64encode(stl_data).decode('utf-8')
                stl_filename = os.path.basename(resolved_stl)
                
                print(f"[SERVER] Opening STL in CAD module: {stl_filename}")
                await sio.emit('cad_data', {
                    'format': 'stl',
                    'data': stl_b64,
                    'filename': stl_filename
                })
            except Exception as e:
                print(f"[SERVER] Warning: Could not preview STL: {e}")
        
        # Progress Callback
        async def on_slicing_progress(percent, message):
            await sio.emit('slicing_progress', {
                'printer': printer_name,
                'percent': percent,
                'message': message
            })
            if percent < 100:
                 await sio.emit('status', {'msg': f"Slicing: {percent}%"})

        result = await audio_loop.printer_agent.print_stl(
            stl_path, 
            printer_name, 
            profile,
            progress_callback=on_slicing_progress,
            root_path=current_project_path
        )
        
        await sio.emit('print_result', result)
        await sio.emit('status', {'msg': f"Print Job: {result.get('status', 'unknown')}"})
        
    except Exception as e:
        print(f"Error printing STL: {e}")
        await sio.emit('error', {'msg': f"Print Failed: {str(e)}"})

@sio.event
async def get_slicer_profiles(sid):
    """Get available OrcaSlicer profiles for manual selection."""
    print("Received get_slicer_profiles request")
    if not feature_flags.PRINTER_CONTROLS:
        await sio.emit('error', {'msg': 'Printer controls are disabled in this phase.'})
        return
    if not audio_loop or not audio_loop.printer_agent:
        await sio.emit('error', {'msg': "Printer Agent not available"})
        return
    
    try:
        profiles = audio_loop.printer_agent.get_available_profiles()
        await sio.emit('slicer_profiles', profiles)
    except Exception as e:
        print(f"Error getting slicer profiles: {e}")
        await sio.emit('error', {'msg': f"Failed to get profiles: {str(e)}"})

@sio.event
async def control_kasa(sid, data):
    if not feature_flags.SMART_HOME_CONTROLS:
        await sio.emit('error', {'msg': 'Smart home controls are disabled in this phase.'})
        return
    # data: { ip, action: "on"|"off"|"brightness"|"color", value: ... }
    ip = data.get('ip')
    action = data.get('action')
    print(f"Kasa Control: {ip} -> {action}")
    
    try:
        success = False
        if action == "on":
            success = await kasa_agent.turn_on(ip)
        elif action == "off":
            success = await kasa_agent.turn_off(ip)
        elif action == "brightness":
            val = data.get('value')
            success = await kasa_agent.set_brightness(ip, val)
        elif action == "color":
            # value is {h, s, v} - convert to tuple for set_color
            h = data.get('value', {}).get('h', 0)
            s = data.get('value', {}).get('s', 100)
            v = data.get('value', {}).get('v', 100)
            success = await kasa_agent.set_color(ip, (h, s, v))
        
        if success:
            await sio.emit('kasa_update', {
                'ip': ip,
                'is_on': True if action == "on" else (False if action == "off" else None),
                'brightness': data.get('value') if action == "brightness" else None,
            })
 
        else:
             await sio.emit('error', {'msg': f"Failed to control device {ip}"})

    except Exception as e:
         print(f"Error controlling kasa: {e}")
         await sio.emit('error', {'msg': f"Kasa Control Error: {str(e)}"})

@sio.event
async def get_settings(sid):
    await sio.emit('settings', SETTINGS)
    if audio_loop is not None:
        await _publish_audio_mode(
            audio_loop._audio_mode_state if audio_loop._audio_mode_state != "idle" else "ready",
            audio_loop.audio_route,
            audio_loop._audio_mode_error,
        )
    else:
        await _publish_audio_mode("ready", SETTINGS.get("audio_route"), "")

@sio.event
async def update_settings(sid, data):
    # Generic update
    print(f"Updating settings keys: {sorted(data.keys()) if isinstance(data, dict) else 'invalid'}")
    
    # Handle specific keys if needed
    if "tool_permissions" in data:
        SETTINGS["tool_permissions"].update(data["tool_permissions"])
        for name in SENSITIVE_TOOLS:
            SETTINGS["tool_permissions"][name] = True
        if audio_loop:
            audio_loop.update_permissions(SETTINGS["tool_permissions"])
            
    if "face_auth_enabled" in data:
        if not feature_flags.FACE_AUTHENTICATION:
            SETTINGS["face_auth_enabled"] = False
            await sio.emit('auth_status', {'authenticated': True})
        else:
            SETTINGS["face_auth_enabled"] = data["face_auth_enabled"]
            if not data["face_auth_enabled"]:
                await sio.emit('auth_status', {'authenticated': True})
                if authenticator:
                    authenticator.stop() 

    if "camera_flipped" in data:
        SETTINGS["camera_flipped"] = data["camera_flipped"]
        print(f"[SERVER] Camera flip set to: {data['camera_flipped']}")

    if "workstation_mode" in data:
        SETTINGS["workstation_mode"] = bool(data.get("workstation_mode"))
    if "workstation_dashboard_display" in data:
        SETTINGS["workstation_dashboard_display"] = str(data.get("workstation_dashboard_display") or "")
    if "workstation_lab_display" in data:
        SETTINGS["workstation_lab_display"] = str(data.get("workstation_lab_display") or "")
    if "lab_presentation" in data:
        SETTINGS["lab_presentation"] = bool(data.get("lab_presentation"))
        await sio.emit("workstation_command", {"action": "presentation", "enabled": SETTINGS["lab_presentation"]})
    if "hardware_mode" in data:
        SETTINGS["hardware_mode"] = normalize_hardware_mode(data.get("hardware_mode"))

    if "audio_route" in data:
        requested = normalize_audio_route(data.get("audio_route"))
        if uses_python_audio(requested):
            SETTINGS["audio_route"] = "standard"
            if audio_loop:
                audio_loop.set_audio_route("standard")
                if audio_loop._capture_wanted:
                    audio_loop.capture_enabled = True
                    audio_loop.set_paused(False)
            print("[SERVER] Audio route set to Standard Audio.", flush=True)
            await sio.emit('audio_mode', {'state': 'ready', 'route': 'standard', 'error': ''})
        else:
            SETTINGS["audio_route"] = "macos_voice_processing"
            if audio_loop:
                audio_loop.set_audio_route("macos_voice_processing")
                ready = await _prepare_audio_mode(audio_loop, force=True)
                if ready:
                    if audio_loop._capture_wanted:
                        audio_loop.capture_enabled = True
                        audio_loop.set_paused(False)
                    print("[SERVER] Audio route set to macOS Echo Cancellation.", flush=True)
                else:
                    audio_loop.capture_enabled = False
                    audio_loop.set_paused(True)
            else:
                error = await _selftest_echo_cancellation()
                if error:
                    await sio.emit('audio_mode', {'state': 'failed', 'route': 'macos_voice_processing', 'error': error})
                    print(f"[SERVER] {error}", flush=True)
                else:
                    print("[SERVER] Audio route set to macOS Echo Cancellation.", flush=True)
                    await sio.emit('audio_mode', {'state': 'ready', 'route': 'macos_voice_processing', 'error': ''})

    save_settings()
    # Broadcast new full settings
    await sio.emit('settings', SETTINGS)


# Deprecated/Mapped for compatibility if frontend still uses specific events
@sio.event
async def hardware_action(sid, data):
    payload = data if isinstance(data, dict) else {}
    if payload.get("source") == "usb":
        await sio.emit("lab_control", {"ok": False, "reason": "usb-not-connected"}, room=sid)
        return
    if normalize_hardware_mode(SETTINGS.get("hardware_mode")) != "simulated":
        await sio.emit("lab_control", {"ok": False, "reason": "hardware-off"}, room=sid)
        return
    event = hardware_control_event(payload.get("action"), "simulated")
    await sio.emit("lab_control", event)
    if event.get("ok") and event.get("action") == "open_lab":
        await sio.emit("workstation_command", {"action": "open_lab"})
    if event.get("ok") and event.get("action") in {"presentation_on", "presentation_off"}:
        SETTINGS["lab_presentation"] = event.get("action") == "presentation_on"
        save_settings()
        await sio.emit("workstation_command", {"action": "presentation", "enabled": SETTINGS["lab_presentation"]})
        await sio.emit("settings", SETTINGS)


@sio.event
async def get_tool_permissions(sid):
    await sio.emit('tool_permissions', SETTINGS["tool_permissions"])

@sio.event
async def update_tool_permissions(sid, data):
    print(f"Updating permissions (legacy event): {data}")
    SETTINGS["tool_permissions"].update(data)
    save_settings()
    
    if audio_loop:
        audio_loop.update_permissions(SETTINGS["tool_permissions"])
    # Broadcast update to all
    await sio.emit('tool_permissions', SETTINGS["tool_permissions"])

if __name__ == "__main__":
    uvicorn.run(
        "server:app_socketio", 
        host="127.0.0.1", 
        port=8642,  # Must match BACKEND_PORT in electron/main.js.
        reload=False, # Reload enabled causes spawn of worker which might miss the event loop policy patch
        loop="asyncio",
        reload_excludes=["temp_cad_gen.py", "output.stl", "*.stl"]
    )
