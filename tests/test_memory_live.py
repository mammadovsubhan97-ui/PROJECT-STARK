"""Live Gemini session test for approved-memory recall.

Uses a temporary database and the same model, voice session settings, and
recall tool as the application. It does not open the owner's memory database.
"""

import asyncio
import os
import re
import tempfile
import unittest
from pathlib import Path

from dotenv import dotenv_values
from google import genai
from google.genai import types

from api_key import select_gemini_key
from memory_db import RECALL_TOOL, MemoryStore
from personality import SYSTEM_INSTRUCTION

MODEL = "models/gemini-2.5-flash-native-audio-preview-12-2025"
QUESTION = "Remind me my favorite food and my favorite color."


def _redact(text: str) -> str:
    return re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[redacted]", text)


def _load_key():
    saved = dotenv_values(Path(__file__).resolve().parents[1] / "backend" / ".env").get("GEMINI_API_KEY")
    key, _source = select_gemini_key(saved, os.getenv("GEMINI_API_KEY"))
    return key


class MemoryLiveTests(unittest.TestCase):
    def test_the_session_instruction_requires_the_memory_tool(self):
        self.assertIn("recall_approved_memories", SYSTEM_INSTRUCTION)
        self.assertEqual(RECALL_TOOL["name"], "recall_approved_memories")

    def test_spoken_and_typed_turns_use_the_synthetic_database(self):
        key = _load_key()
        if not key:
            self.skipTest("Gemini API key is not configured")
        try:
            spoken, typed = asyncio.run(self._exercise(key))
        except Exception as exc:
            self.fail(_redact(str(exc)))
        self.assertIn("pizza", spoken[0].lower())
        self.assertIn("green", spoken[0].lower())
        self.assertIn("not blue", spoken[0].lower())
        self.assertNotIn("pizza", spoken[1].lower(), spoken[1] + " calls=" + ",".join(spoken[2]))
        self.assertIn("green", spoken[1].lower())
        self.assertIn("recall_approved_memories", spoken[2])
        self.assertIn("pizza", typed.lower())
        self.assertIn("green", typed.lower())
        self.assertIn("not blue", typed.lower())
        for invented in ("lamb", "rogan", "dolma", "navy"):
            self.assertNotIn(invented, spoken[0].lower())
            self.assertNotIn(invented, typed.lower())

    async def _exercise(self, key):
        tmp = tempfile.TemporaryDirectory()
        store = MemoryStore(Path(tmp.name) / "jarvis.sqlite")
        store.set_share_enabled(True)
        for sentence in (
            "Jarvis, remember that my favorite food is pizza.",
            "Jarvis, remember that my favorite color is green, not blue.",
        ):
            remembered = store.record_turn("User", sentence)
            store.set_approval(remembered["command"]["memory"]["id"], True)
        client = genai.Client(http_options={"api_version": "v1beta"}, api_key=key)
        spoken_config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[{"google_search": {}}, {"function_declarations": [RECALL_TOOL]}],
        )
        try:
            async with client.aio.live.connect(model=MODEL, config=spoken_config) as session:
                await session.send_client_content(
                    turns={"parts": [{"text": store.authoritative_recall(QUESTION)}]},
                    turn_complete=False,
                )
                await session.send_client_content(
                    turns={"parts": [{"text": QUESTION}]},
                    turn_complete=True,
                )
                typed, _typed_calls = await _collect_speech(session, store, QUESTION)
            async with client.aio.live.connect(model=MODEL, config=spoken_config) as session:
                first, calls = await _ask(session, store, QUESTION)
                store.forget("pizza")
                second, calls_again = await _ask(session, store, "What is my favorite food and my favorite color?")
        finally:
            store.close()
            tmp.cleanup()
        return (first, second, calls + calls_again), typed


async def _ask(session, store, question):
    await session.send_realtime_input(text=question)
    return await _collect_speech(session, store, question)


async def _collect_speech(session, store=None, question=""):
    speech = []
    calls = []

    async def read():
        async for response in session.receive():
            if response.tool_call and store is not None:
                responses = []
                for call in response.tool_call.function_calls:
                    calls.append(call.name)
                    asked = question
                    if call.args and call.args.get("question"):
                        asked = call.args.get("question")
                    responses.append(types.FunctionResponse(
                        id=call.id,
                        name=call.name,
                        response={"result": store.authoritative_recall(asked)},
                    ))
                await session.send_tool_response(function_responses=responses)
            content = response.server_content
            if content and content.output_transcription and content.output_transcription.text:
                speech.append(content.output_transcription.text)
            if content and content.turn_complete and "".join(speech).strip():
                return

    await asyncio.wait_for(read(), 35)
    return "".join(speech), calls


if __name__ == "__main__":
    unittest.main()
