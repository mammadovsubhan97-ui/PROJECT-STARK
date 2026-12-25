"""Trusted CAD agent tests. No model-written Python is executed."""

import asyncio
import tempfile
import unittest

from cad_agent import CAD_EXECUTION_DISABLED, CadAgent, _execute_generated_cad


class CadAgentTests(unittest.TestCase):
    def test_agent_creation(self):
        agent = CadAgent()
        self.assertIsNotNone(agent)
        self.assertIsNone(agent.model)

    def test_generated_python_is_not_executed(self):
        with self.assertRaises(RuntimeError) as raised:
            _execute_generated_cad("print('no')")
        self.assertEqual(str(raised.exception), CAD_EXECUTION_DISABLED)

    def test_a_cube_prompt_builds_without_an_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            result = asyncio.run(agent.generate_prototype("Make a 10 mm cube"))
            self.assertIsNotNone(result)
            self.assertEqual(result["dimensions"]["x"], 10)
            self.assertEqual(result["validation"]["printability"]["class"], "preliminary")

    def test_a_dimensioned_plate_is_built_from_the_spoken_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            result = asyncio.run(agent.generate_prototype(
                "Design a flat rectangular plate, 100 mm long, 60 mm wide, 5 mm thick, "
                "with four 6 mm diameter holes, one near each corner."
            ))
            self.assertIsNotNone(result)
            self.assertEqual(result["dimensions"]["x"], 100)
            self.assertEqual(result["dimensions"]["y"], 60)
            self.assertEqual(result["dimensions"]["z"], 5)
            self.assertEqual(sum(1 for feature in result["features"] if feature["kind"] == "hole"), 4)

    def test_an_ambiguous_plate_asks_for_the_missing_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            result = asyncio.run(agent.generate_prototype("design a plate with holes"))
            self.assertIsNone(result)
            self.assertIn("millimetres", agent.last_error)

    def test_live_user_requests_build_through_the_trusted_agent(self):
        requests = (
            (
                "Jarvis, create a flat plate, 100 by 60 by 5 millimetres, with four 6-millimetre diameter holes, one near each corner.",
                (100, 60, 5, 4),
            ),
            (
                "Jarvis, create a 70 by 25 by 8 millimetre bar with two 5-millimetre diameter holes.",
                (70, 25, 8, 2),
            ),
            (
                "create a cylinder with a radius of 15 millimetres, a height of 40 millimetres, and a 6-millimetre diameter hole through its centre.",
                (30, 30, 40, 1),
            ),
        )
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            for prompt, (x, y, z, holes) in requests:
                result = asyncio.run(agent.generate_prototype(prompt))
                self.assertIsNotNone(result, agent.last_error)
                self.assertAlmostEqual(result["dimensions"]["x"], x, places=1)
                self.assertAlmostEqual(result["dimensions"]["y"], y, places=1)
                self.assertAlmostEqual(result["dimensions"]["z"], z, places=1)
                self.assertEqual(sum(1 for feature in result["features"] if feature["kind"] == "hole"), holes)

            failed = asyncio.run(agent.generate_prototype("design a plate with holes"))
            self.assertIsNone(failed)
            kept = agent.current_payload()
            self.assertIsNotNone(kept)
            self.assertEqual(kept["dimensions"]["z"], 40)

            filled = asyncio.run(agent.generate_prototype(
                "design a plate with holes",
                params={"length": 100, "width": 60, "thickness": 5, "hole_count": 4, "hole_diameter": 6, "corner_holes": True, "shape": "plate"},
            ))
            self.assertIsNotNone(filled, agent.last_error)
            self.assertEqual(filled["dimensions"]["x"], 100)
            self.assertEqual(sum(1 for feature in filled["features"] if feature["kind"] == "hole"), 4)

            agent.last_requirements = {
                "text": "flat plate with four holes",
                "length": 100,
                "width": 60,
                "height": 5,
                "hole_count": 4,
                "hole_diameter": None,
                "corner_holes": True,
                "shape": "plate",
            }
            follow = asyncio.run(agent.generate_prototype("6 millimetres"))
            self.assertIsNotNone(follow, agent.last_error)
            holes = [feature for feature in follow["features"] if feature["kind"] == "hole"]
            self.assertEqual(len(holes), 4)

    def test_hole_diameter_iteration_keeps_the_plate_and_hole_positions(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            first = asyncio.run(agent.generate_prototype(
                "Jarvis, create a rectangular plate, 100 by 60 by 5 millimetres, with four 6-millimetre diameter holes."
            ))
            self.assertIsNotNone(first, agent.last_error)
            before = agent.store.load_current_record()
            positions = [
                (feature["x"], feature["y"])
                for feature in before["instruction"]["features"]
                if feature["kind"] == "hole"
            ]
            changed = asyncio.run(agent.iterate_prototype(
                "Increase the hole diameter to 8 millimetres and keep everything else unchanged."
            ))
            self.assertIsNotNone(changed, agent.last_error)
            self.assertEqual(changed["version"], first["version"] + 1)
            self.assertEqual(changed["dimensions"]["x"], 100)
            self.assertEqual(changed["dimensions"]["y"], 60)
            self.assertEqual(changed["dimensions"]["z"], 5)
            record = agent.store.load_current_record()
            holes = [feature for feature in record["instruction"]["features"] if feature["kind"] == "hole"]
            self.assertEqual(len(holes), 4)
            self.assertTrue(all(abs(feature["radius"] * 2 - 8) < 0.01 for feature in holes))
            self.assertEqual([(feature["x"], feature["y"]) for feature in holes], positions)
            original = agent.store.load_record(first["model_id"], first["version"])
            self.assertTrue(all(
                abs(feature["radius"] * 2 - 6) < 0.01
                for feature in original["instruction"]["features"]
                if feature["kind"] == "hole"
            ))
            params_changed = asyncio.run(agent.iterate_prototype(
                "keep everything else unchanged",
                params={"hole_diameter": 7},
            ))
            self.assertIsNotNone(params_changed, agent.last_error)
            self.assertEqual(params_changed["version"], changed["version"] + 1)

    def test_requested_sizes_change_without_moving_holes(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            first = asyncio.run(agent.generate_prototype(
                "create a rectangular plate, 100 by 60 by 5 millimetres, with four 6-millimetre diameter holes."
            ))
            self.assertIsNotNone(first, agent.last_error)
            positions = [
                (feature["x"], feature["y"])
                for feature in agent.store.load_current_record()["instruction"]["features"]
                if feature["kind"] == "hole"
            ]
            longer = asyncio.run(agent.iterate_prototype("make the length 110 millimetres"))
            self.assertIsNotNone(longer, agent.last_error)
            self.assertEqual(longer["dimensions"]["x"], 110)
            self.assertEqual(longer["dimensions"]["y"], 60)
            thicker = asyncio.run(agent.iterate_prototype("make the thickness 8 millimetres"))
            self.assertIsNotNone(thicker, agent.last_error)
            self.assertEqual(thicker["dimensions"]["z"], 8)
            holes = [
                feature for feature in agent.store.load_current_record()["instruction"]["features"]
                if feature["kind"] == "hole"
            ]
            self.assertEqual([(feature["x"], feature["y"]) for feature in holes], positions)
            self.assertTrue(all(abs(feature["radius"] * 2 - 6) < 0.01 for feature in holes))
            counted = asyncio.run(agent.iterate_prototype("change the hole count to 2", params={"hole_count": 2}))
            self.assertIsNotNone(counted, agent.last_error)
            remaining = [
                feature for feature in agent.store.load_current_record()["instruction"]["features"]
                if feature["kind"] == "hole"
            ]
            self.assertEqual(len(remaining), 2)
            self.assertEqual([(feature["x"], feature["y"]) for feature in remaining], positions[:2])
            original = agent.store.load_record(first["model_id"], first["version"])
            self.assertEqual(original["instruction"]["features"][0]["length"], 100)

            cylinder = CadAgent(project_root=tmp)
            built = asyncio.run(cylinder.generate_prototype(
                "create a cylinder with a radius of 15 millimetres, a height of 40 millimetres, and a 6-millimetre diameter hole through its centre."
            ))
            self.assertIsNotNone(built, cylinder.last_error)
            wider = asyncio.run(cylinder.iterate_prototype("make the radius 18 millimetres"))
            self.assertIsNotNone(wider, cylinder.last_error)
            self.assertAlmostEqual(wider["dimensions"]["x"], 36, places=1)
            hole = next(
                feature for feature in cylinder.store.load_current_record()["instruction"]["features"]
                if feature["kind"] == "hole"
            )
            self.assertAlmostEqual(hole["radius"] * 2, 6, places=2)

    def test_iteration_rejects_a_measured_size_that_misses_the_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            first = asyncio.run(agent.generate_prototype(
                "create a rectangular plate, 100 by 60 by 5 millimetres, with four 6-millimetre diameter holes."
            ))
            self.assertIsNotNone(first, agent.last_error)
            current = agent.store.load_current_record()["instruction"]
            failed = asyncio.run(agent.iterate_prototype(
                "make the length 110 millimetres",
                instruction=current,
            ))
            self.assertIsNone(failed)
            self.assertIn("does not match the requested dimensions", agent.last_error)
            kept = agent.current_payload()
            self.assertEqual(kept["version"], first["version"])
            self.assertEqual(kept["dimensions"]["x"], 100)

    def test_a_failed_fillet_is_not_saved_as_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            first = asyncio.run(agent.generate_prototype("Make a 10 mm cube"))
            self.assertIsNotNone(first, agent.last_error)
            failed = asyncio.run(agent.iterate_prototype("make the fillet 20 millimetres"))
            self.assertIsNone(failed)
            self.assertIn("fillet", agent.last_error)
            kept = agent.current_payload()
            self.assertEqual(kept["version"], first["version"])
            self.assertEqual(kept["volume_mm3"], first["volume_mm3"])
            generated = asyncio.run(agent.generate_prototype(
                "Make a 10 mm cube",
                params={"fillet": 20},
            ))
            self.assertIsNone(generated)
            self.assertIn("fillet", agent.last_error)

    def test_restore_shows_the_saved_model_without_a_new_version(self):
        from pathlib import Path
        from lab_session import lab_notice, spoken_lab_restore
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            built = asyncio.run(agent.generate_prototype("Make a 10 mm cube"))
            version = built["version"]
            restored = agent.current_payload()
            self.assertEqual(restored["version"], version)
            self.assertEqual(restored["model_id"], "cube")
            notice = lab_notice(restored)
            self.assertIn("show_lab_model", notice)
            self.assertIn("cube", notice)
            self.assertNotIn(restored["data"][:24], notice)
            spoken = spoken_lab_restore(restored)
            self.assertIn("was not regenerated", spoken)
            again = agent.current_payload()
            self.assertEqual(again["version"], version)
        source = (Path(__file__).resolve().parents[1] / "backend" / "ada.py").read_text(encoding="utf-8")
        personality = (Path(__file__).resolve().parents[1] / "backend" / "personality.py").read_text(encoding="utf-8")
        self.assertIn("show_lab_model", source)
        self.assertIn("show_lab_model", personality)
        self.assertIn("lab_notice", source)

    def test_the_lab_tracks_model_id_and_export_filename(self):
        from pathlib import Path
        window = (Path(__file__).resolve().parents[1] / "src" / "components" / "CadWindow.jsx").read_text(encoding="utf-8")
        server = (Path(__file__).resolve().parents[1] / "backend" / "server.py").read_text(encoding="utf-8")
        app = (Path(__file__).resolve().parents[1] / "src" / "App.jsx").read_text(encoding="utf-8")
        self.assertIn("MODEL ID", window)
        self.assertIn("EXPORT FILE", window)
        self.assertIn("data?.model_id", window)
        self.assertIn("restore", server)
        self.assertIn("current_payload()", server)
        self.assertIn("data?.restore", app)
        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            built = asyncio.run(agent.generate_prototype("Make a 10 mm cube"))
            self.assertEqual(built["model_id"], "cube")
            self.assertEqual(built["export_name"], "cube-v001.stl")
            self.assertFalse(built["exported"])
            self.assertFalse(built["preview"])

    def test_generate_and_iterate_accept_the_same_numeric_fields(self):
        from pathlib import Path
        source = Path(__file__).resolve().parents[1] / "backend" / "ada.py"
        text = source.read_text(encoding="utf-8")
        generate = text.split("generate_cad = {", 1)[1].split("run_web_agent = {", 1)[0]
        iterate = text.split("iterate_cad_tool = {", 1)[1].split("export_cad_tool = {", 1)[0]
        for field in (
            "shape", "feature", "length", "width", "height", "thickness", "radius",
            "hole_count", "hole_diameter", "corner_holes", "angle", "fillet", "chamfer",
        ):
            self.assertIn(f'"{field}"', generate)
            self.assertIn(f'"{field}"', iterate)


if __name__ == "__main__":
    unittest.main()
