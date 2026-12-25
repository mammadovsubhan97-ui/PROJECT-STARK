"""A natural spoken visual question is answered from a JPEG, not from a refusal.

The JPEG is generated in memory and sent the same way Electron sends a camera
frame: base64 text that the backend must decode before the Gemini turn. It is
not written to disk.
"""

import asyncio
import base64
import io
import os
import re
import unittest
from pathlib import Path

import PIL.Image
import PIL.ImageDraw
from dotenv import dotenv_values
from google import genai
from google.genai import types

from api_key import select_gemini_key
from personality import SYSTEM_INSTRUCTION
from vision_session import NO_FRAME, SEE_FRAME, REUSE_FRAME, VisionSession, decode_camera_jpeg

SPOKEN = "Hey, right now I am holding something. Can you tell me what's that?"

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"


def _redact(text: str) -> str:
    return re.sub(r"AIza[0-9A-Za-z_\\-]{10,}", "[redacted]", text)


def _load_key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    return key


def _synthetic_jpeg() -> bytes:
    image = PIL.Image.new("RGB", (480, 320), (220, 20, 20))
    draw = PIL.ImageDraw.Draw(image)
    draw.rectangle((40, 40, 440, 280), fill=(220, 20, 20), outline=(255, 255, 255), width=8)
    draw.text((120, 140), "PINEAPPLE", fill=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


class VisionLiveTests(unittest.TestCase):
    def test_a_synthetic_frame_is_seen_before_the_answer(self):
        key = _load_key()
        if not key:
            self.skipTest("Gemini API key is not configured")
        root = Path(__file__).resolve().parents[1]
        before = {path.name for path in (root / "backend" / "memory").glob("*") if path.is_file()}
        try:
            seen, follow, blind = asyncio.run(_exercise(key, _synthetic_jpeg()))
        except Exception as exc:
            self.fail(_redact(str(exc)))
        after = {path.name for path in (root / "backend" / "memory").glob("*") if path.is_file()}
        self.assertEqual(before, after)
        self.assertIn("pineapple", seen.lower())
        self.assertNotIn("visual context", seen.lower())
        self.assertTrue("red" in seen.lower() or "crimson" in seen.lower())
        self.assertNotIn("visual context", follow.lower(), follow)
        self.assertFalse(
            any(phrase in follow.lower() for phrase in ("cannot see", "can't see", "do not see", "unable to identify")),
            follow,
        )
        self.assertTrue(
            any(word in follow.lower() for word in ("red", "pineapple", "frame", "background", "colour", "color")),
            follow,
        )
        self.assertNotIn("pineapple", blind.lower())
        self.assertTrue(any(word in blind.lower() for word in ("cannot", "can't", "do not see", "don't see", "unable")))


async def _exercise(key, jpeg):
    vision = VisionSession()
    vision.grant()
    decision = vision.interpret(SPOKEN, new_utterance=True)
    if decision["action"] != "capture":
        raise AssertionError(decision["action"])
    delivered = decode_camera_jpeg(base64.b64encode(jpeg).decode("ascii"))
    if delivered != jpeg:
        raise AssertionError("camera payload was not delivered as a JPEG")
    client = genai.Client(http_options={"api_version": "v1beta"}, api_key=key)
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        output_audio_transcription={},
        input_audio_transcription={},
        system_instruction=SYSTEM_INSTRUCTION,
    )
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        await session.send_client_content(
            turns=_turn(delivered, f"{SEE_FRAME}\n\n{SPOKEN}"),
            turn_complete=True,
        )
        seen = await _collect(session)
        follow_up = "what colour is it?"
        vision.begin_capture()
        vision.mark_sent()
        follow = vision.interpret(follow_up, new_utterance=True)
        if follow["action"] != "reuse":
            raise AssertionError(follow["action"])
        await session.send_client_content(
            turns=_turn(delivered, f"{REUSE_FRAME}\n\n{follow_up}"),
            turn_complete=True,
        )
        follow_answer = await _collect(session)
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        await session.send_client_content(
            turns=_turn(None, NO_FRAME + " What am I holding?"),
            turn_complete=True,
        )
        blind = await _collect(session)
    return seen, follow_answer, blind


def _turn(jpeg, text):
    parts = []
    if jpeg:
        parts.append(types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"))
    parts.append(types.Part(text=text))
    return types.Content(role="user", parts=parts)


async def _collect(session):
    speech = []

    async def read():
        async for response in session.receive():
            content = response.server_content
            if content and content.output_transcription and content.output_transcription.text:
                speech.append(content.output_transcription.text)
            if content and content.turn_complete and "".join(speech).strip():
                return

    await asyncio.wait_for(read(), 30)
    return "".join(speech)


if __name__ == "__main__":
    unittest.main()
