"""Normal questions still get a spoken Gemini reply.

Camera off sends only the question. Camera on sends one JPEG first, then the
same questions. Replies are transcribed speech, not a mocked response.
"""

import asyncio
import io
import os
import re
import unittest
from pathlib import Path

import PIL.Image
from dotenv import dotenv_values
from google import genai
from google.genai import types

from api_key import select_gemini_key
from audio_turn import PREFIX_PADDING_MS, SILENCE_DURATION_MS
from personality import ACTIVITY_HANDLING, SYSTEM_INSTRUCTION, VOICE_NAME

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"
HELLO = "Hello, can you hear me?"
HERE = "Are you here?"


def _redact(text: str) -> str:
    return re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[redacted]", text)


def _load_key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    return key


def _jpeg() -> bytes:
    image = PIL.Image.new("RGB", (64, 48), (20, 40, 60))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=70)
    return buffer.getvalue()


class ConversationLiveTests(unittest.TestCase):
    def test_ordinary_questions_are_answered_with_the_camera_off_and_on(self):
        key = _load_key()
        if not key:
            self.skipTest("Gemini API key is not configured")
        try:
            off, on = asyncio.run(_exercise(key))
        except Exception as exc:
            self.fail(_redact(str(exc)))
        for label, reply in (("camera off hello", off[0]), ("camera off here", off[1]), ("camera on hello", on[0]), ("camera on here", on[1])):
            self.assertTrue(reply.strip(), label)
            self.assertNotIn("visual context", reply.lower(), f"{label}: {reply}")


def _config():
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        output_audio_transcription={},
        input_audio_transcription={},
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
                silence_duration_ms=SILENCE_DURATION_MS,
                prefix_padding_ms=PREFIX_PADDING_MS,
            ),
        ),
    )


async def _ask(session, text):
    await session.send_realtime_input(text=text)
    return await _collect(session)


async def _exercise(key):
    client = genai.Client(http_options={"api_version": "v1beta"}, api_key=key)
    config = _config()
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        off = [await _ask(session, HELLO), await _ask(session, HERE)]
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        jpeg = _jpeg()
        await session.send_client_content(
            turns=types.Content(
                role="user",
                parts=[
                    types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"),
                    types.Part(text="A camera frame is attached. Say camera ready."),
                ],
            ),
            turn_complete=True,
        )
        await _collect(session)
        on = [await _ask(session, HELLO), await _ask(session, HERE)]
    return off, on


async def _collect(session):
    speech = []

    async def read():
        async for response in session.receive():
            content = response.server_content
            if content and content.output_transcription and content.output_transcription.text:
                speech.append(content.output_transcription.text)
            if content and content.turn_complete and "".join(speech).strip():
                return

    await asyncio.wait_for(read(), 25)
    return "".join(speech)


if __name__ == "__main__":
    unittest.main()
