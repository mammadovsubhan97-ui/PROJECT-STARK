"""macOS Voice Processing bridge.

The helper is a local executable built from native/VoiceProcessing.swift.
This module does not import the Gemini client and does not read an API key.
"""

import queue
import struct
import subprocess
import threading
import time
from pathlib import Path

PACKET_MAGIC = b"JVP1"
KIND_MICROPHONE = 1
KIND_SPEAKER = 2
KIND_FLUSH = 3

from app_paths import native_dir, packaged, resource_dir

ROOT = resource_dir()
SOURCE = native_dir() / "VoiceProcessing.swift"
BINARY = native_dir() / "jarvis-voice-processing"


def interpret_voice_report(text: str) -> dict:
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("vp "):
            line = line[3:]
        if "=" not in line:
            continue
        parts = line.split()
        if len(parts) > 1 and all("=" in part for part in parts):
            for part in parts:
                key, value = part.split("=", 1)
                values[key.strip()] = value.strip()
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def selftest_failure(report: dict) -> str:
    if report.get("result") == "ok" and report.get("voice_processing") == "true":
        try:
            frames = int(report.get("input_frames", "0"))
        except ValueError:
            frames = 0
        if frames > 0:
            return ""
        return "Voice Processing started but no microphone frames arrived."
    return report.get("error") or "macOS Echo Cancellation failed to start."


VOICE_START_TIMEOUT = 12.0
VOICE_START_ATTEMPTS = 3


def ensure_binary() -> Path:
    if BINARY.is_file():
        return BINARY
    if packaged():
        raise RuntimeError("The packaged macOS Voice Processing tool is missing.")
    if not SOURCE.is_file():
        raise RuntimeError("The macOS Voice Processing source is missing.")
    BINARY.parent.mkdir(parents=True, exist_ok=True)
    compile_command = [
        "swiftc",
        "-O",
        "-parse-as-library",
        "-o",
        str(BINARY),
        str(SOURCE),
        "-framework",
        "AVFAudio",
        "-framework",
        "CoreAudio",
        "-framework",
        "AudioToolbox",
    ]
    completed = subprocess.run(compile_command, capture_output=True, text=True, timeout=120)
    if completed.returncode != 0 or not BINARY.is_file():
        detail = (completed.stderr or completed.stdout or "swiftc failed").strip()
        raise RuntimeError(f"The macOS Voice Processing tool did not compile. {detail[-400:]}")
    return BINARY


def run_selftest(timeout: float = 10.0) -> dict:
    """Start Voice Processing without Gemini and return its stderr report."""
    binary = ensure_binary()
    completed = subprocess.run(
        [str(binary), "selftest"],
        capture_output=True,
        timeout=timeout,
    )
    report = interpret_voice_report(completed.stderr.decode("utf-8", errors="replace"))
    report["returncode"] = str(completed.returncode)
    failure = selftest_failure(report)
    report["ok"] = "yes" if not failure and completed.returncode == 0 else "no"
    if failure:
        report["error"] = failure
    return report


class VoiceBridge:
    """One Voice Processing process. It owns both capture and playback."""

    def __init__(self):
        binary = ensure_binary()
        self.proc = subprocess.Popen(
            [str(binary), "bridge"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        self.queue = queue.Queue(maxsize=128)
        self.underruns = 0
        self.overflows = 0
        self.buffered_ms = 0
        self.error = ""
        self.failed = False
        self.last_log = ""
        self.ready = threading.Event()
        print(f"[ADA DEBUG] [AUDIO] Starting Voice Processing helper at {binary}", flush=True)
        self._write_lock = threading.Lock()
        self._closed = False
        threading.Thread(target=self._read_stderr, name="voice-processing-log", daemon=True).start()
        threading.Thread(target=self._read_stdout, name="voice-processing-mic", daemon=True).start()

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None and not self._closed

    def wait_ready(self, timeout: float = VOICE_START_TIMEOUT):
        deadline = timeout
        waited = 0.0
        while waited < deadline:
            if self.failed:
                raise RuntimeError(self.error or "macOS Echo Cancellation failed to start.")
            if self._closed or self.proc.poll() is not None:
                raise RuntimeError(self.error or self.last_log or "macOS Echo Cancellation stopped.")
            if self.ready.wait(0.1):
                break
            waited += 0.1
        if self.failed:
            raise RuntimeError(self.error or "macOS Echo Cancellation failed to start.")
        if not self.ready.is_set():
            detail = self.error or self.last_log
            if detail:
                raise RuntimeError(f"macOS Echo Cancellation did not start in time. {detail}")
            raise RuntimeError("macOS Echo Cancellation did not start in time.")
        if not self.alive:
            raise RuntimeError(self.error or self.last_log or "macOS Echo Cancellation stopped.")

    def read_chunk(self, timeout: float = 0.2):
        try:
            return self.queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def write_speaker(self, pcm: bytes):
        self._write(KIND_SPEAKER, pcm)

    def flush(self):
        self._write(KIND_FLUSH, b"")

    def close(self):
        self._closed = True
        proc = self.proc
        if proc.poll() is not None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()

    def _write(self, kind: int, payload: bytes):
        if not self.alive or self.proc.stdin is None:
            raise RuntimeError(self.error or "macOS Echo Cancellation is not running.")
        header = PACKET_MAGIC + struct.pack("<II", kind, len(payload))
        with self._write_lock:
            self.proc.stdin.write(header)
            if payload:
                self.proc.stdin.write(payload)
            self.proc.stdin.flush()

    def _read_exact(self, size: int):
        remaining = size
        chunks = []
        while remaining:
            chunk = self.proc.stdout.read(remaining)
            if not chunk:
                return None
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)

    def _read_stdout(self):
        while not self._closed:
            header = self._read_exact(12)
            if not header:
                break
            if header[:4] != PACKET_MAGIC:
                self.failed = True
                self.error = "The audio bridge sent an unknown packet."
                self.ready.set()
                break
            kind, length = struct.unpack("<II", header[4:])
            if length > 64 * 1024:
                self.failed = True
                self.error = "The audio bridge sent an oversized packet."
                self.ready.set()
                break
            payload = self._read_exact(length) if length else b""
            if payload is None:
                break
            if kind != KIND_MICROPHONE or not payload:
                continue
            self.ready.set()
            try:
                self.queue.put_nowait(payload)
            except queue.Full:
                try:
                    self.queue.get_nowait()
                except queue.Empty:
                    pass
                try:
                    self.queue.put_nowait(payload)
                except queue.Full:
                    pass

    def _read_stderr(self):
        stream = self.proc.stderr
        if stream is None:
            return
        for raw in stream:
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            print(f"[ADA DEBUG] [AUDIO] {text}", flush=True)
            self.last_log = text
            if text.startswith("vp error="):
                self.error = text.split("=", 1)[1]
            if "result=failed" in text:
                self.failed = True
                if not self.error:
                    self.error = "macOS Echo Cancellation failed to start."
                self.ready.set()
            if "result=ready" in text or "result=ok" in text:
                self.ready.set()
            if "underruns=" in text:
                report = interpret_voice_report(text)
                try:
                    underruns = int(report.get("underruns", "0"))
                    overflows = int(report.get("overflows", "0"))
                    buffered = int(report.get("playback_buffered_ms", "0"))
                except ValueError:
                    underruns = self.underruns
                    overflows = self.overflows
                    buffered = self.buffered_ms
                if underruns > self.underruns or overflows > self.overflows:
                    print(
                        f"[ADA DEBUG] [AUDIO] Playback buffer buffered_ms={buffered} "
                        f"underruns={underruns} overflows={overflows}.",
                        flush=True,
                    )
                self.underruns = underruns
                self.overflows = overflows
                self.buffered_ms = buffered


def start_ready_bridge(attempts: int = VOICE_START_ATTEMPTS, timeout: float = VOICE_START_TIMEOUT) -> VoiceBridge:
    last_error = "macOS Echo Cancellation failed to start."
    for attempt in range(1, attempts + 1):
        bridge = None
        try:
            bridge = VoiceBridge()
            bridge.wait_ready(timeout)
            if bridge.failed or not bridge.alive:
                raise RuntimeError(bridge.error or "macOS Echo Cancellation stopped.")
            return bridge
        except Exception as exc:
            last_error = str(exc) or last_error
            print(f"[ADA DEBUG] [AUDIO] Echo Cancellation start attempt {attempt} failed: {last_error}", flush=True)
            if bridge is not None:
                bridge.close()
            time.sleep(0.35)
    raise RuntimeError(last_error)
