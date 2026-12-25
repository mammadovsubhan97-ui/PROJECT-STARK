"""A synthetic screenshot is read only after the screen tool reply finishes.

The JPEG is created in memory. It is not written to disk and it is not a
capture of this computer.
"""

import asyncio
import io
import os
import re
import unittest
from pathlib import Path

import PIL.Image
import PIL.ImageDraw
import PIL.ImageFont
from dotenv import dotenv_values
from google import genai
from google.genai import types

from api_key import select_gemini_key
from personality import SYSTEM_INSTRUCTION, VOICE_NAME
from screen_session import SCREEN_NOTE

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"


def _redact(text: str) -> str:
    return re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[redacted]", text)


def _load_key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    return key


def _synthetic_screenshot() -> bytes:
    image = PIL.Image.new("RGB", (960, 540), (12, 18, 32))
    draw = PIL.ImageDraw.Draw(image)
    font = PIL.ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 42)
    draw.text((40, 80), "PINEAPPLE", fill=(255, 220, 80), font=font)
    draw.text((40, 180), "SyntaxError: unexpected EOF", fill=(255, 255, 255), font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


class ScreenLiveTests(unittest.TestCase):
    def test_a_synthetic_screenshot_is_explained_after_the_tool(self):
        key = _load_key()
        if not key:
            self.skipTest("Gemini API key is not configured")
        try:
            hello, called, answer = asyncio.run(_exercise(key, _synthetic_screenshot()))
        except Exception as exc:
            self.fail(_redact(str(exc)))
        self.assertNotIn("analyze_current_screen", hello.lower())
        self.assertTrue(hello.strip())
        self.assertEqual(called, "analyze_current_screen")
        lowered = answer.lower()
        self.assertTrue("pineapple" in lowered or "syntaxerror" in lowered or "unexpected eof" in lowered, answer)
        self.assertNotIn("visual context", lowered)


async def _exercise(key, jpeg):
    client = genai.Client(http_options={"api_version": "v1beta"}, api_key=key)
    config = types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        output_audio_transcription={},
        system_instruction=SYSTEM_INSTRUCTION,
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
            )
        ),
        tools=[{"function_declarations": [{
            "name": "analyze_current_screen",
            "description": "Capture one fresh screenshot when the owner asks about his screen, code, or an error.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "question": {"type": "STRING"},
                    "target": {"type": "STRING"},
                },
                "required": ["question"],
            },
        }]}],
    )
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        await session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text="Hello, can you hear me?")]),
            turn_complete=True,
        )
        hello_kind, hello_call, hello = await _take(session, stop_on_tool=True)
        if hello_kind == "tool":
            raise AssertionError("a greeting called the screen tool")
        await session.send_client_content(
            turns=types.Content(role="user", parts=[types.Part(text="Why am I getting this error?")]),
            turn_complete=True,
        )
        kind, call, _early = await _take(session, stop_on_tool=True)
        if kind != "tool" or call is None:
            raise AssertionError(f"screen question did not call the tool: {_early}")
        await session.send_tool_response(function_responses=types.FunctionResponse(
            id=call.id,
            name=call.name,
            response={"result": "Reply with only the word READY. Do not describe the screen."},
        ))
        await _take(session, stop_on_tool=False, timeout=20)
        await session.send_client_content(
            turns=types.Content(role="user", parts=[
                types.Part.from_bytes(data=jpeg, mime_type="image/jpeg"),
                types.Part(text=f"{SCREEN_NOTE}\n\nWhy am I getting this error?"),
            ]),
            turn_complete=True,
        )
        _kind, _call, answer = await _take(session, stop_on_tool=False, timeout=30)
    return hello, call.name, answer


async def _take(session, stop_on_tool, timeout=25):
    speech = []

    async def read():
        async for response in session.receive():
            if response.tool_call and stop_on_tool:
                return "tool", response.tool_call.function_calls[0], "".join(speech)
            content = response.server_content
            if content and content.output_transcription and content.output_transcription.text:
                speech.append(content.output_transcription.text)
            if content and content.turn_complete and "".join(speech).strip():
                return "speech", None, "".join(speech)
        return "end", None, "".join(speech)

    return await asyncio.wait_for(read(), timeout)


if __name__ == "__main__":
    unittest.main()
