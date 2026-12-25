"""Trusted Blender bridge tests. No model-written Python is executed."""

import asyncio
import json
import os
import socket
import tempfile
import time
import unittest
from pathlib import Path

from blender_agent import (
    BLENDER_CODE_EXECUTION,
    BlenderAgent,
    is_blender_stop,
    spoken_blender_failure,
)
from blender_bridge import HOST, BlenderBridge, BlenderBridgeError
from blender_schema import BlenderSchemaError, validate_operation
from cad_store import CadStore


class BlenderSchemaTests(unittest.TestCase):
    def test_unknown_operation_is_rejected(self):
        with self.assertRaises(BlenderSchemaError):
            validate_operation("exec", {"code": "import os"})

    def test_create_requires_millimetre_sizes(self):
        op, checked = validate_operation("create", {
            "shape": "plate",
            "name": "demo plate",
            "length": 40,
            "width": 20,
            "thickness": 5,
        })
        self.assertEqual(op, "create")
        self.assertEqual(checked["height"], 5)

    def test_file_name_cannot_include_a_path(self):
        agent = BlenderAgent(project_root=tempfile.mkdtemp())
        self.assertIsNone(agent.save_blend("../secret"))
        self.assertIn("file name", agent.last_error)

    def test_existing_blender_files_get_a_versioned_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = BlenderAgent(project_root=tmp)
            existing = agent._root() / "StarkCube.blend"
            existing.write_bytes(b"old-blend")
            chosen = agent._available_path(agent._root(), "StarkCube.blend")
            self.assertEqual(chosen.name, "StarkCube-v002.blend")
            self.assertEqual(existing.read_bytes(), b"old-blend")

    def test_generated_python_stays_disabled(self):
        self.assertFalse(BLENDER_CODE_EXECUTION)

    def test_stop_phrase_is_recognised(self):
        self.assertTrue(is_blender_stop("Jarvis, stop using Blender"))
        self.assertFalse(is_blender_stop("open Blender"))


class BlenderBridgeTests(unittest.TestCase):
    def test_bridge_stays_inactive_until_enabled(self):
        bridge = BlenderBridge(project_root=".")
        with self.assertRaises(BlenderBridgeError):
            bridge.request("status", {})

    def test_localhost_request_without_token_is_rejected(self):
        bridge = BlenderBridge(project_root=".")
        bridge.port = 8771
        bridge.enable()
        try:
            with socket.create_connection((HOST, bridge.port), timeout=0.3):
                listening = True
        except OSError:
            listening = False
        if not listening:
            self.skipTest("Blender bridge is not running in this unit test.")
        payload = json.dumps({"token": "wrong", "op": "status", "params": {}}) + "\n"
        with socket.create_connection((HOST, bridge.port), timeout=2) as conn:
            conn.sendall(payload.encode("utf-8"))
            reply = conn.recv(4096).decode("utf-8")
        self.assertIn("not authenticated", reply)
        bridge.revoke()

    def test_second_grant_keeps_the_same_session_token(self):
        bridge = BlenderBridge(project_root=".")
        first = bridge.enable()
        second = bridge.enable()
        self.assertEqual(first, second)
        self.assertTrue(bridge.enabled)
        bridge.revoke()
        self.assertFalse(bridge.enabled)
        self.assertEqual(bridge.token, "")

    def test_failure_causes_are_distinct(self):
        self.assertEqual(
            spoken_blender_failure("Blender control is off. Enable BLEND first.", "permission_denied"),
            "Blender control is off. Enable BLEND first.",
        )
        self.assertEqual(
            spoken_blender_failure("The Blender session is not authenticated.", "invalid_token"),
            "The Blender session token was rejected.",
        )
        self.assertEqual(
            spoken_blender_failure("The Blender bridge is disconnected.", "bridge_disconnected"),
            "The Blender bridge is disconnected.",
        )
        self.assertEqual(
            spoken_blender_failure("Blender is not running. It is not installed in Applications.", "blender_not_running"),
            "Blender is not running.",
        )


class BlenderPermissionSyncTests(unittest.TestCase):
    def test_conversation_uses_the_session_granted_before_it_starts(self):
        from ada import AudioLoop

        agent = BlenderAgent(project_root=tempfile.mkdtemp())
        denied = AudioLoop(blender_agent=BlenderAgent(project_root=tempfile.mkdtemp()))
        off = asyncio.run(denied.handle_blender_tool("blender_open", {}))
        self.assertEqual(off, "Blender control is off. Enable BLEND first.")

        agent.grant()
        token = agent.bridge.token
        conversation = AudioLoop(blender_agent=agent)
        self.assertIs(conversation.blender_agent, agent)
        self.assertTrue(conversation.blender_agent.enabled)
        agent.grant()
        self.assertEqual(conversation.blender_agent.bridge.token, token)

        conversation.revoke_blender()
        after = asyncio.run(conversation.handle_blender_tool("blender_create", {"shape": "cube"}))
        self.assertEqual(after, "Blender control is off. Enable BLEND first.")
        self.assertFalse(agent.enabled)


@unittest.skipUnless(Path("/Applications/Blender.app/Contents/MacOS/Blender").is_file(), "Blender is not installed")
class BlenderLiveMeshTests(unittest.TestCase):
    def test_import_lab_plate_and_create_a_new_object(self):
        lab_current = Path("projects/lab/current.json")
        store = CadStore(Path.cwd())
        record = store.load_current_record()
        if record is None:
            self.skipTest("There is no current Engineering Lab model.")
        lab_history = Path("projects/lab") / record["model_id"] / "history.json"
        before_current = lab_current.read_text() if lab_current.is_file() else None
        before_history = lab_history.read_text() if lab_history.is_file() else None
        with tempfile.TemporaryDirectory() as tmp:
            agent = BlenderAgent(project_root=Path.cwd())
            agent.bridge.port = 8766
            agent.grant()
            try:
                imported = agent.import_lab_model(background=True)
                self.assertIsNotNone(imported, agent.last_error)
                dims = imported["dimensions_mm"]
                expected = record["dimensions"]
                self.assertAlmostEqual(dims["x"], expected["x"], delta=1.0)
                self.assertAlmostEqual(dims["y"], expected["y"], delta=1.0)
                self.assertAlmostEqual(dims["z"], expected["z"], delta=1.0)
                created = agent.run("create", {
                    "shape": "cube",
                    "name": "stark cube",
                    "length": 20,
                    "width": 20,
                    "height": 20,
                }, background=True)
                self.assertIsNotNone(created, agent.last_error)
                self.assertAlmostEqual(created["dimensions_mm"]["x"], 20, delta=0.6)
                moved = agent.run("modify", {
                    "object": "stark cube",
                    "x": 30,
                    "rz": 15,
                    "scale": 1,
                }, background=True)
                self.assertIsNotNone(moved, agent.last_error)
                self.assertAlmostEqual(moved["location_mm"]["x"], 30, delta=0.6)
                self.assertGreater(moved["dimensions_mm"]["x"], 19)
                self.assertLess(moved["dimensions_mm"]["x"], 30)
                coloured = agent.run("material", {"object": "stark cube", "colour": "cyan"}, background=True)
                self.assertIsNotNone(coloured, agent.last_error)
                self.assertEqual(coloured["base_color"], [0.1, 0.75, 0.85])
                self.assertEqual(coloured["viewport_color"], [0.1, 0.75, 0.85])
                self.assertFalse(coloured["stl_materials"])
                bevelled = agent.run("bevel", {"object": "stark cube", "width": 1}, background=True)
                self.assertIsNotNone(bevelled, agent.last_error)
                saved = agent.save_blend("phase12-test", overwrite=True, background=True)
                self.assertIsNotNone(saved, agent.last_error)
                exported = agent.export_stl("phase12-cube", "stark cube", overwrite=True, background=True)
                self.assertIsNotNone(exported, agent.last_error)
                self.assertAlmostEqual(exported["dimensions_mm"]["local_x"], 20, delta=1.0)
                self.assertAlmostEqual(exported["dimensions_mm"]["x"], 24.5, delta=1.0)
                preview = agent.show_in_lab("stark cube", background=True)
                self.assertIsNotNone(preview, agent.last_error)
                self.assertEqual(preview["source"], "blender")
                self.assertEqual(preview["units"], "mm")
            finally:
                agent.revoke()
                if agent.bridge.process and agent.bridge.process.poll() is None:
                    agent.bridge.process.terminate()
                    try:
                        agent.bridge.process.wait(timeout=5)
                    except Exception:
                        agent.bridge.process.kill()
        if before_current is not None:
            self.assertEqual(lab_current.read_text(), before_current)
        if before_history is not None:
            self.assertEqual(lab_history.read_text(), before_history)
        current = store.current()
        if current:
            self.assertEqual(current.get("model_id"), record["model_id"])
            self.assertEqual(current.get("version"), record["version"])

    def test_one_grant_covers_consecutive_tools_until_revoke(self):
        from ada import AudioLoop

        agent = BlenderAgent(project_root=Path.cwd())
        agent.bridge.port = 8767
        conversation = AudioLoop(blender_agent=agent)
        denied = asyncio.run(conversation.handle_blender_tool("blender_create", {
            "shape": "cube",
            "name": "sync cube",
            "length": 12,
            "width": 12,
            "height": 12,
        }))
        self.assertEqual(denied, "Blender control is off. Enable BLEND first.")
        agent.grant()
        original_ensure = agent.bridge.ensure_session
        agent.bridge.ensure_session = lambda background=False: original_ensure(background=True)
        try:
            created = asyncio.run(conversation.handle_blender_tool("blender_create", {
                "shape": "cube",
                "name": "sync cube",
                "length": 12,
                "width": 12,
                "height": 12,
            }))
            self.assertIn("Blender updated", created, created)
            self.assertNotIn("off", created.lower())
            moved = asyncio.run(conversation.handle_blender_tool("blender_modify", {
                "object": "sync cube",
                "x": 8,
            }))
            self.assertIn("Blender updated", moved, moved)
            coloured = asyncio.run(conversation.handle_blender_tool("blender_material", {
                "object": "sync cube",
                "colour": "red",
            }))
            self.assertIn("Blender updated", coloured, coloured)
            conversation.revoke_blender()
            after = asyncio.run(conversation.handle_blender_tool("blender_modify", {
                "object": "sync cube",
                "x": 4,
            }))
            self.assertEqual(after, "Blender control is off. Enable BLEND first.")
        finally:
            agent.revoke()
            if agent.bridge.process and agent.bridge.process.poll() is None:
                agent.bridge.process.terminate()
                try:
                    agent.bridge.process.wait(timeout=5)
                except Exception:
                    agent.bridge.process.kill()

    def test_visible_blender_handshake_survives_idle_and_creates_testcube(self):
        agent = BlenderAgent(project_root=Path.cwd())
        agent.bridge.port = 8769
        agent.grant()
        try:
            agent.bridge.ensure_session(background=False)
            first = agent.bridge.request("status", {})
            self.assertEqual(first.get("units"), "mm")
            time.sleep(1.5)
            idle = agent.bridge.request("status", {})
            self.assertEqual(idle.get("units"), "mm")
            before = {item["name"] for item in idle.get("objects") or []}
            created = agent.run("create", {
                "shape": "cube",
                "name": "TestCube",
                "length": 40,
                "width": 40,
                "height": 40,
            }, background=False)
            self.assertIsNotNone(created, agent.last_error)
            self.assertEqual(created["name"], "TestCube")
            self.assertAlmostEqual(created["dimensions_mm"]["x"], 40, delta=0.6)
            self.assertAlmostEqual(created["dimensions_mm"]["y"], 40, delta=0.6)
            self.assertAlmostEqual(created["dimensions_mm"]["z"], 40, delta=0.6)
            after = agent.bridge.request("status", {})
            names = {item["name"] for item in after.get("objects") or []}
            self.assertIn("TestCube", names)
            self.assertTrue(before.issubset(names))
        finally:
            agent.revoke()
            if agent.bridge.process and agent.bridge.process.poll() is None:
                agent.bridge.process.terminate()
                try:
                    agent.bridge.process.wait(timeout=5)
                except Exception:
                    agent.bridge.process.kill()


if __name__ == "__main__":
    unittest.main()
