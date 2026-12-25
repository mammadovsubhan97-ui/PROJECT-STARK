"""Microphone format, turn-taking, and transcript assembly.

Pure helpers so the live session can be checked without opening a microphone
or reading an API key.
"""

import audioop
import re
import struct
import time

INPUT_SAMPLE_RATE = 16000
INPUT_SAMPLE_WIDTH = 2
INPUT_CHANNELS = 1
INPUT_MIME = "audio/pcm;rate=16000"
# A natural pause. Gemini commits the turn after this much non-speech.
# The previous setting was 650 ms. Restore 650 if a mid-sentence pause is cut off.
# 550 ms is the intermediate trial.
SILENCE_DURATION_MS = 500
PREFIX_PADDING_MS = 300
# Speaker bleed is quieter than a person speaking over the reply.
BARGE_IN_RMS = 1800
# Keep a short lead so Gemini bursts do not overflow the speaker, without
# delaying the first sound. The native helper used to hold only ~5.5 s and
# dropped the oldest samples when a long reply arrived faster than realtime.
PLAYBACK_SAMPLE_RATE = 24000
PLAYBACK_LEAD_S = 0.28
PLAYBACK_MIN_LEAD_S = 0.16
PLAYBACK_MAX_LEAD_S = 1.20
PLAYBACK_TAIL_S = 0.35

class PlaybackClock:
    """Track submitted speaker audio so playback stays ordered and paced.

    Gemini Live often delivers a long reply faster than realtime. Writing every
    chunk immediately is fine only while the speaker buffer can hold the burst.
    This clock keeps a short lead in the helper and reports how long the
    speakers will still be playing, so mute cannot tear the helper down
    mid-sentence.
    """

    def __init__(self, sample_rate: int = PLAYBACK_SAMPLE_RATE, clock=None):
        self.sample_rate = sample_rate
        self._now = clock or time.monotonic
        self.lead_s = PLAYBACK_LEAD_S
        self.underruns = 0
        self._origin = None
        self._submitted_s = 0.0

    def reset(self):
        self._origin = None
        self._submitted_s = 0.0

    def note_chunk(self, pcm: bytes, now=None) -> float:
        now = self._now() if now is None else now
        duration = len(pcm or b"") / float(self.sample_rate * 2)
        if duration <= 0:
            return self.remaining(now)
        if self._origin is None or self.remaining(now) <= 0:
            self._origin = now
            self._submitted_s = 0.0
        self._submitted_s += duration
        return self.remaining(now)

    def remaining(self, now=None) -> float:
        if self._origin is None:
            return 0.0
        now = self._now() if now is None else now
        return max(0.0, self._submitted_s - (now - self._origin))

    def wait_s(self, now=None) -> float:
        extra = self.remaining(now) - self.lead_s
        return extra if extra > 0.012 else 0.0

    def note_underrun(self):
        self.underruns += 1
        self.lead_s = min(PLAYBACK_MAX_LEAD_S, max(self.lead_s, PLAYBACK_MIN_LEAD_S) + 0.08)

    def playing(self, now=None) -> bool:
        return self.remaining(now) > 0


class TurnLatency:
    """Per-turn durations. The log has no transcript and no audio."""

    def __init__(self, silence_ms: int, clock=None):
        self.silence_ms = silence_ms
        self._now = clock or time.monotonic
        self.turn = 0
        self._speech = None
        self._silence = None
        self._first_audio = None
        self._playback = None
        self._tool_at = None
        self._tool_name = ""

    def speech_detected(self):
        if self._speech is not None and self._silence is None and self._first_audio is None:
            return
        self.turn += 1
        self._speech = self._now()
        self._silence = None
        self._first_audio = None
        self._playback = None
        print(f"[LATENCY] turn={self.turn} event=speech-detected", flush=True)

    def silence_detected(self):
        if self._speech is None or self._silence is not None:
            return
        self._silence = self._now()
        heard = int((self._silence - self._speech) * 1000)
        print(
            f"[LATENCY] turn={self.turn} event=silence-detected speech_ms={heard} silence_setting_ms={self.silence_ms}",
            flush=True,
        )

    def first_audio(self):
        if self._first_audio is not None:
            return
        now = self._now()
        self._first_audio = now
        parts = [f"[LATENCY] turn={self.turn} event=first-audio"]
        if self._silence is not None:
            parts.append(f"since_silence_ms={int((now - self._silence) * 1000)}")
        if self._speech is not None:
            parts.append(f"since_speech_ms={int((now - self._speech) * 1000)}")
        print(" ".join(parts), flush=True)

    def playback_started(self):
        if self._playback is not None or self._first_audio is None:
            return
        now = self._now()
        self._playback = now
        gap = int((now - self._first_audio) * 1000)
        print(f"[LATENCY] turn={self.turn} event=playback-start since_first_audio_ms={gap}", flush=True)

    def tool_started(self, name: str):
        safe = "".join(ch for ch in (name or "tool") if ch.isalnum() or ch == "_")[:40] or "tool"
        self._tool_at = self._now()
        self._tool_name = safe
        self._first_audio = None
        self._playback = None
        print(f"[LATENCY] turn={self.turn} event=tool-start name={safe}", flush=True)

    def tool_finished(self, name: str = ""):
        if self._tool_at is None:
            return
        safe = "".join(ch for ch in (name or self._tool_name) if ch.isalnum() or ch == "_")[:40] or self._tool_name
        elapsed = int((self._now() - self._tool_at) * 1000)
        self._tool_at = None
        print(f"[LATENCY] turn={self.turn} event=tool-end name={safe} tool_ms={elapsed}", flush=True)


def public_error(exc: BaseException) -> str:
    """Error text safe to print. Credentials are removed."""
    if isinstance(exc, BaseExceptionGroup):
        parts = [public_error(item) for item in exc.exceptions]
        return "; ".join(part for part in parts if part)
    text = f"{type(exc).__name__}: {exc}"
    text = re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[redacted]", text)
    text = re.sub(r"Bearer\s+\S+", "Bearer [redacted]", text, flags=re.IGNORECASE)
    return text[:500]


def pcm_levels(pcm: bytes, bars: int = 64) -> list:
    """Coarse meter values for the display. The samples themselves are not logged."""
    count = len(pcm) // INPUT_SAMPLE_WIDTH
    if count <= 0:
        return [0] * bars
    samples = struct.unpack(f"<{count}h", pcm[:count * INPUT_SAMPLE_WIDTH])
    step = max(1, count // bars)
    levels = []
    for index in range(bars):
        window = samples[index * step:(index + 1) * step]
        peak = max((abs(sample) for sample in window), default=0)
        levels.append(min(255, peak // 128))
    return levels


AUDIO_ROUTE_STANDARD = "standard"
AUDIO_ROUTE_VOICE_PROCESSING = "macos_voice_processing"


def normalize_audio_route(value) -> str:
    """Echo Cancellation is the default. Only an explicit Standard Audio choice leaves it."""
    if value == AUDIO_ROUTE_STANDARD:
        return AUDIO_ROUTE_STANDARD
    return AUDIO_ROUTE_VOICE_PROCESSING


def launch_audio_route(saved=None, microphone_status="") -> str:
    """Every launch prefers Echo Cancellation. A saved Standard Audio choice does not carry over."""
    del saved, microphone_status
    return AUDIO_ROUTE_VOICE_PROCESSING


def uses_python_audio(route) -> bool:
    return normalize_audio_route(route) == AUDIO_ROUTE_STANDARD


def active_microphone_source(browser_requested: bool = False, route: str = AUDIO_ROUTE_VOICE_PROCESSING) -> str:
    """The one microphone Gemini hears.

    Standard Audio uses PyAudio. macOS Echo Cancellation uses the Voice
    Processing bridge. Browser capture is a level meter only, and only while
    Standard Audio is selected. A request to move the uplink into Chromium is
    ignored because that path left the session live and the microphone closed.
    """
    del browser_requested
    if normalize_audio_route(route) == AUDIO_ROUTE_VOICE_PROCESSING:
        return "voice_processing"
    return "pyaudio"


def pcm_rms(pcm: bytes) -> int:
    count = len(pcm) // INPUT_SAMPLE_WIDTH
    if count <= 0:
        return 0
    return audioop.rms(pcm, INPUT_SAMPLE_WIDTH)


def capture_format_from_stream(stream, opened_rate: int, opened_channels: int):
    """Format of the frames returned by stream.read().

    The installed PyAudio Stream has no get_rate or get_channels. Those calls
    throw, and the capture loop was dropping every chunk before it could be
    queued. PortAudio already delivers the rate and channel count requested
    when the stream was opened.
    """
    del stream
    return opened_rate, opened_channels


def to_pcm16_mono_16k(pcm: bytes, sample_rate: int, channels: int, sample_width: int = 2, state=None):
    """Return 16 kHz mono 16-bit PCM and the resampler state. Frames are kept."""
    if sample_width != INPUT_SAMPLE_WIDTH:
        pcm = audioop.lin2lin(pcm, sample_width, INPUT_SAMPLE_WIDTH)
    if channels == 2:
        pcm = audioop.tomono(pcm, INPUT_SAMPLE_WIDTH, 0.5, 0.5)
    elif channels != 1:
        raise ValueError(f"Unsupported channel count: {channels}")
    if sample_rate != INPUT_SAMPLE_RATE:
        pcm, state = audioop.ratecv(
            pcm, INPUT_SAMPLE_WIDTH, 1, sample_rate, INPUT_SAMPLE_RATE, state
        )
    return pcm, state


def microphone_uplink(pcm: bytes, assistant_playing: bool, barge_rms: int = BARGE_IN_RMS):
    """Forward the microphone frame unchanged.

    Chromium echo cancellation removes the assistant before this audio is
    queued. A loudness check cannot tell her voice from the owner's, and
    treating a loud frame as a barge-in stops playback mid-sentence. Gemini's
    interrupted signal is what stops playback. Frames are not dropped, so a
    quiet pause can still close the turn.
    """
    del assistant_playing, barge_rms
    return pcm, False


def should_stop_playback(server_interrupted: bool) -> bool:
    """Stop speakers only for a confirmed model interruption.

    An input transcription event is not an interruption. Her own words can be
    transcribed while a turn is still playing, and clearing the buffer there
    makes the voice stutter.
    """
    return bool(server_interrupted)


def accumulate_user_transcript(previous: str, incoming: str):
    """Latest user utterance.

    The live API sends either a growing transcript or a corrected one. A
    correction that changes language must replace the text, not be glued on.
    A short non-overlapping piece is a new chunk and is appended.
    """
    incoming = incoming or ""
    previous = previous or ""
    if not incoming:
        return previous
    if not previous or incoming.startswith(previous) or previous.startswith(incoming):
        return incoming
    if len(incoming) >= max(8, len(previous) // 2):
        return incoming
    return previous + incoming
