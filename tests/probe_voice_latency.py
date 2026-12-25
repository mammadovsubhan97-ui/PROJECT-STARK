"""Timed Gemini replies for the silence setting. Prints durations only."""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

from dotenv import dotenv_values
from google import genai
from google.genai import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from api_key import select_gemini_key
from audio_turn import INPUT_MIME, PREFIX_PADDING_MS
from personality import ACTIVITY_HANDLING, SYSTEM_INSTRUCTION, VOICE_NAME

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"
CHUNK = 2048


def _key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    if not key:
        raise SystemExit("Gemini API key is not configured")
    return key


def _speech(text: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "speech.wav"
        subprocess.run(
            ["say", "-o", str(path), "--file-format=WAVE", "--data-format=LEI16@16000", text],
            check=True,
            capture_output=True,
        )
        with wave.open(str(path)) as handle:
            if handle.getframerate() != 16000 or handle.getnchannels() != 1 or handle.getsampwidth() != 2:
                raise RuntimeError("Speech sample is not 16 kHz mono")
            return handle.readframes(handle.getnframes())


def _silence(seconds: float) -> bytes:
    return b"\x00\x00" * int(16000 * seconds)


async def _send(session, pcm: bytes):
    cursor = 0
    started = time.monotonic()
    while cursor < len(pcm):
        piece = pcm[cursor:cursor + CHUNK]
        cursor += len(piece)
        await session.send_realtime_input(media=types.Blob(data=piece, mime_type=INPUT_MIME))
        delay = started + (cursor / 32000) - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)


async def _measure(silence_ms: int, trials: int):
    speech = _speech("Hello there.")
    results = []
    for _trial in range(trials):
        first = asyncio.get_running_loop().create_future()

        async def listen(session):
            async for response in session.receive():
                if getattr(response, "data", None) and not first.done():
                    first.set_result(time.monotonic())
                    return

        client = genai.Client(http_options={"api_version": "v1beta"}, api_key=_key())
        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=SYSTEM_INSTRUCTION,
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
                )
            ),
            realtime_input_config=types.RealtimeInputConfig(
                activity_handling=ACTIVITY_HANDLING,
                automatic_activity_detection=types.AutomaticActivityDetection(
                    disabled=False,
                    silence_duration_ms=silence_ms,
                    prefix_padding_ms=PREFIX_PADDING_MS,
                    start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                ),
            ),
        )
        async with client.aio.live.connect(model=MODEL, config=config) as session:
            task = asyncio.create_task(listen(session))
            await _send(session, speech)
            speech_end = time.monotonic()
            await _send(session, _silence(2.0))
            try:
                heard = await asyncio.wait_for(first, 8)
                elapsed = int((heard - speech_end) * 1000)
            except asyncio.TimeoutError:
                elapsed = None
            task.cancel()
        results.append(elapsed)
        print(f"silence_setting_ms={silence_ms} reply_after_speech_ms={elapsed if elapsed is not None else 'none'}", flush=True)
    return results


async def _pause(silence_ms: int, gap_ms: int):
    first_part = _speech("I am going")
    second_part = _speech("to the shop")
    gap = _silence(gap_ms / 1000)
    markers = {}

    heard = asyncio.get_running_loop().create_future()

    async def listen(session):
        async for response in session.receive():
            if getattr(response, "data", None) and not heard.done():
                heard.set_result(time.monotonic())
                return

    client = genai.Client(http_options={"api_version": "v1beta"}, api_key=_key())
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_INSTRUCTION,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
            )
        ),
        realtime_input_config=types.RealtimeInputConfig(
            activity_handling=ACTIVITY_HANDLING,
            automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False,
                silence_duration_ms=silence_ms,
                prefix_padding_ms=PREFIX_PADDING_MS,
                start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
            ),
        ),
    )
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        task = asyncio.create_task(listen(session))
        await _send(session, first_part)
        markers["gap_start"] = time.monotonic()
        await _send(session, gap)
        markers["second_start"] = time.monotonic()
        await _send(session, second_part)
        markers["speech_end"] = time.monotonic()
        await _send(session, _silence(1.8))
        try:
            when = await asyncio.wait_for(heard, 8)
        except asyncio.TimeoutError:
            when = None
        task.cancel()
    early = when is not None and when < markers["second_start"]
    after = None if when is None else int((when - markers["speech_end"]) * 1000)
    print(
        f"silence_setting_ms={silence_ms} gap_ms={gap_ms} replied_during_gap={str(early).lower()} reply_after_full_phrase_ms={after if after is not None else 'none'}",
        flush=True,
    )
    return early


async def main():
    mode = sys.argv[1]
    silence_ms = int(sys.argv[2])
    if mode == "reply":
        await _measure(silence_ms, int(sys.argv[3]))
    elif mode == "pause":
        await _pause(silence_ms, int(sys.argv[3]))
    else:
        raise SystemExit("Use reply or pause")


if __name__ == "__main__":
    asyncio.run(main())
