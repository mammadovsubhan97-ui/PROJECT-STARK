"""Isolated Gemini Live calls for application and website launching.

No application is opened and no website is loaded. The test only checks that
the spoken request becomes the dedicated tool and that the spoken answer
follows the tool result.
"""

import asyncio
import os
import re
import unittest
from pathlib import Path

from dotenv import dotenv_values
from google import genai
from google.genai import types

from api_key import select_gemini_key
from launch import OPEN_APPLICATION_TOOL, OPEN_WEBSITE_TOOL, result_message
from personality import SYSTEM_INSTRUCTION, VOICE_NAME

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"


def _redact(text: str) -> str:
    return re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[redacted]", text)


def _load_key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    return key


class LaunchLiveTests(unittest.TestCase):
    def test_spoken_requests_call_the_launch_tools_and_wait_for_the_result(self):
        key = _load_key()
        if not key:
            self.skipTest("Gemini API key is not configured")
        try:
            hello, website, site_answer, application, app_answer = asyncio.run(_exercise(key))
        except Exception as exc:
            self.fail(_redact(str(exc)))
        self.assertNotIn("open_website", hello.lower())
        self.assertNotIn("open_application", hello.lower())
        self.assertTrue(hello.strip())
        self.assertEqual(website, "open_website")
        self.assertIn("youtube", site_answer.lower())
        self.assertEqual(application, "open_application")
        self.assertTrue("not installed" in app_answer.lower() or "isn't installed" in app_answer.lower() or "is not installed" in app_answer.lower(), app_answer)
        self.assertNotIn("blender is open", app_answer.lower())


async def _exercise(key):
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
        tools=[{"function_declarations": [OPEN_APPLICATION_TOOL, OPEN_WEBSITE_TOOL]}],
    )
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        hello = await _say(session, "Hello, can you hear me?", reply="")
        website, site_answer = await _say_tool(
            session,
            "Open YouTube.",
            result_message("opened", "YouTube"),
        )
        application, app_answer = await _say_tool(
            session,
            "Launch Blender.",
            result_message("missing", "Blender"),
        )
    return hello, website, site_answer, application, app_answer


async def _say(session, text, reply):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]),
        turn_complete=True,
    )
    kind, call, speech = await _take(session, stop_on_tool=True)
    if kind == "tool":
        raise AssertionError(f"a greeting called {call.name}")
    return speech


async def _say_tool(session, text, result):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]),
        turn_complete=True,
    )
    kind, call, early = await _take(session, stop_on_tool=True)
    if kind != "tool" or call is None:
        raise AssertionError(f"{text!r} did not call a launch tool: {early}")
    await session.send_tool_response(function_responses=types.FunctionResponse(
        id=call.id,
        name=call.name,
        response={"result": result},
    ))
    _kind, _call, speech = await _take(session, stop_on_tool=False, timeout=30)
    return call.name, speech


async def _take(session, stop_on_tool, timeout=25):
    speech = []
    found = None

    async def read():
        nonlocal found
        async for response in session.receive():
            if response.tool_call:
                found = response.tool_call.function_calls[0]
                if stop_on_tool:
                    return
            content = response.server_content
            if content and content.output_transcription and content.output_transcription.text:
                speech.append(content.output_transcription.text)
            if content and content.turn_complete and ("".join(speech).strip() or found):
                return

    await asyncio.wait_for(read(), timeout)
    return ("tool" if found and stop_on_tool else "speech"), found, "".join(speech)


if __name__ == "__main__":
    unittest.main()
