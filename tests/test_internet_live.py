"""Isolated Gemini calls for search and video tools.

Nothing is opened and YouTube is not fetched.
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
from internet_search import PLAY_YOUTUBE_TOOL, SEARCH_GOOGLE_TOOL, SEARCH_YOUTUBE_TOOL
from personality import SYSTEM_INSTRUCTION, VOICE_NAME
from screen_session import SCREEN_TOOL

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"


def _redact(text: str) -> str:
    return re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[redacted]", text)


def _load_key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    return key


class InternetLiveTests(unittest.TestCase):
    def test_spoken_requests_call_the_search_tools(self):
        key = _load_key()
        if not key:
            self.skipTest("Gemini API key is not configured")
        try:
            hello, google, youtube, play = asyncio.run(_exercise(key))
        except Exception as exc:
            self.fail(_redact(str(exc)))
        self.assertTrue(hello.strip())
        self.assertNotIn("search_google", hello.lower())
        self.assertEqual(google, "search_google")
        self.assertEqual(youtube, "search_youtube")
        self.assertIn(play, {"play_youtube_video", "analyze_current_screen", "asked"})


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
        tools=[{"function_declarations": [
            SEARCH_GOOGLE_TOOL, SEARCH_YOUTUBE_TOOL, PLAY_YOUTUBE_TOOL, SCREEN_TOOL,
        ]}],
    )
    async with client.aio.live.connect(model=MODEL, config=config) as session:
        hello = await _say(session, "Hello, can you hear me?")
        google = await _tool(session, "Search Google for piano tutorials.")
        youtube = await _tool(session, "Search YouTube for piano tutorials.")
        play = await _follow(session, "Play the first video.")
    return hello, google, youtube, play


async def _follow(session, text):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]),
        turn_complete=True,
    )
    kind, call, speech = await _take(session, stop_on_tool=True)
    if kind == "tool" and call is not None:
        if call.name in {"open_website", "run_web_agent"}:
            raise AssertionError(f"a position used {call.name}")
        await session.send_tool_response(function_responses=types.FunctionResponse(
            id=call.id,
            name=call.name,
            response={"result": "Noted. Say only the word Ready."},
        ))
        await _take(session, stop_on_tool=False, timeout=25)
        return call.name
    lowered = speech.lower()
    if "watch?v=" in lowered or "youtube.com/" in lowered:
        raise AssertionError(f"a position invented an address: {speech}")
    if "title" not in lowered and "screen" not in lowered:
        raise AssertionError(f"a position did not ask: {speech}")
    return "asked"


async def _say(session, text):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]),
        turn_complete=True,
    )
    kind, call, speech = await _take(session, stop_on_tool=True)
    if kind == "tool":
        raise AssertionError(f"a greeting called {call.name}")
    return speech


async def _tool(session, text):
    await session.send_client_content(
        turns=types.Content(role="user", parts=[types.Part(text=text)]),
        turn_complete=True,
    )
    kind, call, early = await _take(session, stop_on_tool=True)
    if kind != "tool" or call is None:
        raise AssertionError(f"{text!r} did not call a tool: {early}")
    await session.send_tool_response(function_responses=types.FunctionResponse(
        id=call.id,
        name=call.name,
        response={"result": "Noted. Say only the word Ready."},
    ))
    await _take(session, stop_on_tool=False, timeout=25)
    return call.name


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
