"""Local Hey Jarvis detection.

Audio passed to this module is scored in memory and discarded. It is not
written to disk and it is not sent to Gemini.
openWakeWord code is Apache 2.0. The pretrained Hey Jarvis model is
CC BY-NC-SA 4.0. The source repository does not commit the model files.
The public installer does not redistribute those restricted models.
Wake-word detection stays optional and loads only if the user later places
the model files in an approved local directory. Normal Gemini Live voice
conversation does not need the wake-word models. Inference uses the ONNX
Runtime on this Mac. There is no wake-word account or API key.
"""

import os
import threading
import time
from pathlib import Path

os.environ["ORT_DISABLE_TELEMETRY"] = "1"

import numpy as np

REQUIRED_WAKE_MODELS = (
    "hey_jarvis_v0.1.onnx",
    "embedding_model.onnx",
    "melspectrogram.onnx",
)
WAKE_MODEL_KEY = Path(REQUIRED_WAKE_MODELS[0]).stem

FRAME_SAMPLES = 1280
THRESHOLD = 0.5
COOLDOWN_SECONDS = 2.0
MAX_BUFFER_SAMPLES = FRAME_SAMPLES * 4

GO_TO_SLEEP_TOOL = {
    "name": "go_to_sleep",
    "description": (
        "Returns to wake-word standby when the owner says Jarvis, go to sleep, "
        "or clearly asks her to go to sleep. Say one short acknowledgement, then stop the conversation."
    ),
    "parameters": {"type": "OBJECT", "properties": {}},
}

WAKE_ACK = (
    "The owner said Hey Jarvis to wake you. "
    "Reply with only these words and nothing else: At your service, sir."
)
SLEEP_RESULT = "Say only: Standing by, sir."
WAKE_MODELS_MISSING = (
    "Hey Jarvis wake-word models are not installed. "
    "Voice conversation still works. Standby stays off until optional local models are added."
)


def candidate_wake_model_dirs():
    directories = []
    override = (os.environ.get("JARVIS_WAKE_MODEL_DIR") or "").strip()
    if override:
        directories.append(Path(override).expanduser())
    data_dir = (os.environ.get("JARVIS_DATA_DIR") or "").strip()
    if data_dir:
        directories.append(Path(data_dir).expanduser() / "wakeword-models")
    else:
        try:
            from app_paths import data_dir as resolved_data_dir
            directories.append(resolved_data_dir() / "wakeword-models")
        except Exception:
            pass
    try:
        import openwakeword
        directories.append(Path(openwakeword.__file__).resolve().parent / "resources" / "models")
    except Exception:
        pass
    return directories


def resolve_wake_model_dir():
    for directory in candidate_wake_model_dirs():
        if all((directory / name).is_file() for name in REQUIRED_WAKE_MODELS):
            return directory
    return None


def wake_models_available():
    return resolve_wake_model_dir() is not None


class WakeGate:
    """Decide whether one score may activate conversation."""

    def __init__(self, threshold: float = THRESHOLD, cooldown: float = COOLDOWN_SECONDS):
        self.threshold = threshold
        self.cooldown = cooldown
        self.blocked_until = 0.0
        self.latched = False

    def consider(self, score: float, now: float, listening: bool, assistant_speaking: bool) -> bool:
        if not listening or assistant_speaking or self.latched or now < self.blocked_until:
            return False
        if score < self.threshold:
            return False
        self.latched = True
        self.blocked_until = now + self.cooldown
        return True

    def reset(self):
        self.latched = False


class HeyJarvisDetector:
    """Score microphone frames locally. The model loads on the first standby session."""

    def __init__(self, gate: WakeGate | None = None, clock=None):
        self.gate = gate or WakeGate()
        self._now = clock or time.monotonic
        self._model = None
        self._buffer = np.zeros(0, dtype=np.int16)
        self._failed = False

    def reset(self):
        self._buffer = np.zeros(0, dtype=np.int16)
        self.gate.reset()
        if self._model is not None:
            self._model.reset()

    def feed(self, pcm: bytes, listening: bool = True, assistant_speaking: bool = False) -> bool:
        if not pcm or self._failed:
            return False
        samples = np.frombuffer(pcm, dtype=np.int16)
        if samples.size == 0:
            return False
        self._buffer = np.concatenate((self._buffer, samples))
        fired = False
        while self._buffer.size >= FRAME_SAMPLES:
            frame = self._buffer[:FRAME_SAMPLES]
            self._buffer = self._buffer[FRAME_SAMPLES:]
            score = self._score(frame)
            if self.gate.consider(score, self._now(), listening, assistant_speaking):
                fired = True
        if self._buffer.size > MAX_BUFFER_SAMPLES:
            self._buffer = self._buffer[-FRAME_SAMPLES:]
        return fired

    def _score(self, frame: np.ndarray) -> float:
        model = self._load()
        if model is None:
            return 0.0
        prediction = model.predict(frame)
        # A model loaded by path is keyed by its file name, not by "hey_jarvis".
        return float(prediction.get(WAKE_MODEL_KEY, 0.0))

    def _load(self):
        if self._model is not None or self._failed:
            return self._model
        try:
            model_dir = resolve_wake_model_dir()
            if model_dir is None:
                self._failed = True
                print(f"[WAKE] {WAKE_MODELS_MISSING}", flush=True)
                return None
            import onnxruntime
            onnxruntime.disable_telemetry_events()
            from openwakeword.model import Model
            self._model = Model(
                wakeword_models=[str(model_dir / "hey_jarvis_v0.1.onnx")],
                inference_framework="onnx",
                melspec_model_path=str(model_dir / "melspectrogram.onnx"),
                embedding_model_path=str(model_dir / "embedding_model.onnx"),
            )
        except Exception as exc:
            self._failed = True
            print(f"[WAKE] The local Hey Jarvis model did not load: {type(exc).__name__}", flush=True)
            return None
        return self._model


class StandbyMicrophone:
    """One local microphone used only while Gemini is not running."""

    def __init__(self, on_wake, route: str = "standard", device_index=None):
        self._on_wake = on_wake
        self._route = route
        self._device_index = device_index
        self._stop = threading.Event()
        self._thread = None
        self._detector = HeyJarvisDetector()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        self._stop.clear()
        self._detector.reset()
        self._thread = threading.Thread(target=self._run, name="jarvis-standby", daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
            self._thread = None
        self._detector.reset()

    def _run(self):
        if self._route == "macos_voice_processing":
            self._run_voice_processing()
        else:
            self._run_pyaudio()

    def _emit(self):
        callback = self._on_wake
        if callback:
            callback()

    def _run_pyaudio(self):
        import pyaudio
        audio = pyaudio.PyAudio()
        stream = None
        try:
            stream = audio.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=16000,
                input=True,
                input_device_index=self._device_index,
                frames_per_buffer=1024,
            )
            while not self._stop.is_set():
                data = stream.read(1024, exception_on_overflow=False)
                if self._detector.feed(data):
                    self._stop.set()
                    self._emit()
                    return
        except Exception as exc:
            print(f"[WAKE] Standby microphone stopped: {type(exc).__name__}", flush=True)
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            audio.terminate()
            self._detector.reset()

    def _run_voice_processing(self):
        from voice_processing import start_ready_bridge
        bridge = None
        try:
            bridge = start_ready_bridge()
            while not self._stop.is_set():
                data = bridge.read_chunk(0.2)
                if not data:
                    continue
                if self._detector.feed(data):
                    self._stop.set()
                    self._emit()
                    return
        except Exception as exc:
            print(f"[WAKE] Standby microphone stopped: {type(exc).__name__}", flush=True)
        finally:
            if bridge is not None:
                bridge.close()
            self._detector.reset()
