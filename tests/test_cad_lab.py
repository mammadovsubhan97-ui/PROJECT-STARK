import tempfile
import unittest
from pathlib import Path

from cad_build import build_instruction, measure_part
from cad_prompt import (
    CadClarifyError,
    changes_from_prompt,
    instruction_from_prompt,
    measured_matches_requirements,
    requirements_from_prompt,
    resolve_instruction,
)
from cad_schema import CadSchemaError, validate_instruction
from cad_store import CadStore
from cad_validate import validate_geometry


class CadLabTests(unittest.TestCase):
    def test_a_box_is_built_in_millimetres(self):
        instruction = validate_instruction({
            "name": "box",
            "units": "mm",
            "features": [{
                "id": "body",
                "name": "box",
                "kind": "box",
                "length": 10,
                "width": 20,
                "height": 30,
            }],
        })
        checked, part = build_instruction(instruction)
        measured = measure_part(part)
        self.assertTrue(measured["valid"])
        self.assertEqual(measured["x"], 10)
        self.assertEqual(measured["y"], 20)
        self.assertEqual(measured["z"], 30)
        self.assertEqual(measured["volume"], 6000)
        self.assertAlmostEqual(measured["min_z"], 0, places=3)
        report = validate_geometry(checked, part, measured)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["printability"]["class"], "preliminary")
        self.assertTrue(any(item["name"] == "guaranteed_minimum_wall_thickness" for item in report["analysis"]["unavailable"]))

    def test_a_cylinder_and_a_hole_are_real_solids(self):
        cylinder = instruction_from_prompt("Make a cylinder with radius 10 mm and height 30 mm")
        _, cyl = build_instruction(cylinder)
        cyl_size = measure_part(cyl)
        self.assertTrue(cyl_size["valid"])
        self.assertAlmostEqual(cyl_size["z"], 30, places=2)
        boxed = instruction_from_prompt("Make a 40 x 30 x 20 mm box with a 8 mm hole")
        _, cut = build_instruction(boxed)
        cut_size = measure_part(cut)
        self.assertTrue(cut_size["valid"])
        self.assertLess(cut_size["volume"], 40 * 30 * 20)

    def test_fillets_holes_and_a_rotated_bracket_are_trusted_operations(self):
        rounded = instruction_from_prompt("Make a 40 x 30 x 20 mm box with rounded edges and two 6 mm holes")
        kinds = [feature["kind"] for feature in rounded["features"]]
        self.assertEqual(rounded["features"][0].get("fillet"), 1.5)
        self.assertEqual(kinds.count("hole"), 2)
        _, part = build_instruction(rounded)
        self.assertTrue(measure_part(part)["valid"])
        with self.assertRaises(CadClarifyError):
            instruction_from_prompt("design a bracket")
        bracket = instruction_from_prompt("design a 60 x 30 x 5 mm L-bracket with two 4 mm holes")
        checked, solid = build_instruction(bracket)
        self.assertTrue(measure_part(solid)["valid"])
        self.assertGreaterEqual(len(checked["anchors"]), 3)
        self.assertEqual(bracket["features"][0]["length"], 60)
        self.assertEqual(sum(1 for feature in bracket["features"] if feature["kind"] == "hole"), 2)
        rotated = validate_instruction({
            "name": "rotated block",
            "units": "mm",
            "features": [
                {"id": "body", "name": "body", "kind": "box", "length": 30, "width": 10, "height": 8, "rz": 30},
            ],
        })
        _, turned = build_instruction(rotated)
        size = measure_part(turned)
        self.assertTrue(size["valid"])
        self.assertGreater(size["x"], 30)

    def test_the_angled_phone_stand_uses_operations_not_a_single_template(self):
        instruction = instruction_from_prompt("design a professional angled phone stand with a charging cable slot")
        kinds = [feature["kind"] for feature in instruction["features"]]
        ids = [feature["id"] for feature in instruction["features"]]
        self.assertNotIn("phone_stand", kinds)
        self.assertIn("slot", ids)
        self.assertIn("brace", ids)
        self.assertTrue(any(feature.get("fillet") for feature in instruction["features"]))
        self.assertTrue(any(feature.get("rx") for feature in instruction["features"]))
        checked, part = build_instruction(instruction)
        measured = measure_part(part)
        self.assertTrue(measured["valid"])
        self.assertGreater(measured["volume"], 0)
        self.assertAlmostEqual(measured["x"], 80, places=0)
        self.assertAlmostEqual(measured["min_z"], 0, places=2)
        report = validate_geometry(checked, part, measured)
        self.assertIn(report["indicator"], {"green", "amber", "red"})
        sampled = next(item for item in report["analysis"]["measured"] if item["name"] == "sampled_wall_thickness")
        self.assertIn("not a guaranteed minimum thickness", sampled["note"])
        self.assertEqual(report["printability"]["class"], "preliminary")
        self.assertTrue(report["analysis"]["preliminary"])
        wider = changes_from_prompt("make the slot width 16", checked)
        slot = next(feature for feature in wider["features"] if feature["id"] == "slot")
        self.assertEqual(slot["length"], 16)
        steeper = changes_from_prompt("make the angle 22", wider)
        back = next(feature for feature in steeper["features"] if feature["id"] == "back")
        self.assertEqual(back["rx"], 22)

    def test_a_custom_object_can_be_composed_from_operations(self):
        instruction = instruction_from_prompt(
            '{"name":"cable clip","units":"mm","features":['
            '{"id":"body","name":"body","kind":"box","length":36,"width":18,"height":10,"fillet":1.2},'
            '{"id":"slot","name":"cable slot","kind":"cutout","length":8,"width":20,"height":8,"z":2}'
            ']}'
        )
        self.assertEqual(instruction["name"], "cable clip")
        self.assertEqual([feature["kind"] for feature in instruction["features"]], ["box", "cutout"])
        checked, part = build_instruction(instruction)
        measured = measure_part(part)
        self.assertTrue(measured["valid"])
        self.assertAlmostEqual(measured["min_z"], 0, places=2)
        self.assertLess(measured["volume"], 36 * 18 * 10)

    def test_custom_designs_keep_stated_dimensions_and_hole_counts(self):
        plate = instruction_from_prompt(
            "Design a flat rectangular plate, 100 mm long, 60 mm wide, 5 mm thick, "
            "with four 6 mm diameter holes, one near each corner."
        )
        self.assertEqual(plate["features"][0]["length"], 100)
        self.assertEqual(plate["features"][0]["width"], 60)
        self.assertEqual(plate["features"][0]["height"], 5)
        holes = [feature for feature in plate["features"] if feature["kind"] == "hole"]
        self.assertEqual(len(holes), 4)
        self.assertTrue(all(abs(feature["radius"] * 2 - 6) < 0.01 for feature in holes))
        checked, part = build_instruction(plate)
        measured = measure_part(part)
        self.assertEqual(measured["x"], 100)
        self.assertEqual(measured["y"], 60)
        self.assertEqual(measured["z"], 5)
        self.assertTrue(measured_matches_requirements(plate, measured, requirements_from_prompt(
            "Design a flat rectangular plate, 100 mm long, 60 mm wide, 5 mm thick, "
            "with four 6 mm diameter holes, one near each corner."
        )))
        self.assertFalse(measured_matches_requirements(plate, {**measured, "x": 90}, requirements_from_prompt(
            "Design a flat rectangular plate, 100 mm long, 60 mm wide, 5 mm thick, "
            "with four 6 mm diameter holes, one near each corner."
        )))

        bracket = instruction_from_prompt("Design an 80 x 40 x 5 mm mounting bracket with four 4 mm holes.")
        self.assertEqual(bracket["features"][0]["length"], 80)
        self.assertEqual(bracket["features"][0]["width"], 40)
        self.assertEqual(bracket["features"][0]["height"], 5)
        self.assertEqual(sum(1 for feature in bracket["features"] if feature["kind"] == "hole"), 4)
        self.assertTrue(all(
            abs(feature["radius"] * 2 - 4) < 0.01
            for feature in bracket["features"] if feature["kind"] == "hole"
        ))

        bar = instruction_from_prompt("Make a 70 mm long, 25 mm wide, 8 mm thick bar with two 5 mm holes")
        _, bar_part = build_instruction(bar)
        bar_size = measure_part(bar_part)
        self.assertEqual(bar_size["x"], 70)
        self.assertEqual(bar_size["y"], 25)
        self.assertEqual(bar_size["z"], 8)
        self.assertEqual(sum(1 for feature in bar["features"] if feature["kind"] == "hole"), 2)

        tube = instruction_from_prompt(
            "Design a cylinder 15 mm radius and 40 mm tall with a 6 mm hole through the centre"
        )
        _, tube_part = build_instruction(tube)
        tube_size = measure_part(tube_part)
        self.assertAlmostEqual(tube_size["z"], 40, places=2)
        self.assertLess(tube_size["volume"], 3.1416 * 15 * 15 * 40)

        rounded = instruction_from_prompt("Make a 50 x 50 x 10 mm block with rounded edges of 2 mm")
        self.assertEqual(rounded["features"][0]["fillet"], 2)
        _, rounded_part = build_instruction(rounded)
        self.assertTrue(measure_part(rounded_part)["valid"])
        impossible = validate_instruction({
            "name": "cube",
            "units": "mm",
            "features": [{
                "id": "body",
                "name": "cube",
                "kind": "box",
                "length": 10,
                "width": 10,
                "height": 10,
                "fillet": 20,
            }],
        })
        with self.assertRaises(CadSchemaError):
            build_instruction(impossible)
        impossible_chamfer = validate_instruction({
            "name": "cube",
            "units": "mm",
            "features": [{
                "id": "body",
                "name": "cube",
                "kind": "box",
                "length": 10,
                "width": 10,
                "height": 10,
                "chamfer": 20,
            }],
        })
        with self.assertRaises(CadSchemaError):
            build_instruction(impossible_chamfer)

        mismatched = resolve_instruction(
            "Design an 80 x 40 x 5 mm mounting bracket with four 4 mm holes.",
            '{"name":"bracket","units":"mm","features":['
            '{"id":"base","name":"base","kind":"box","length":50,"width":30,"height":6},'
            '{"id":"hole_1","name":"hole 1","kind":"hole","radius":3,"depth":10}'
            "]}",
        )
        self.assertEqual(mismatched["features"][0]["length"], 80)
        self.assertEqual(sum(1 for feature in mismatched["features"] if feature["kind"] == "hole"), 4)

        with self.assertRaises(CadClarifyError):
            instruction_from_prompt("design a plate with holes")

    def test_equivalent_spoken_dimension_formats_are_normalized(self):
        phrases = (
            "create a flat plate, 100 by 60 by 5 millimetres, with four 6-millimetre diameter holes, one near each corner.",
            "create a flat plate, 100 x 60 x 5 mm, with four 6 mm diameter holes, one near each corner.",
            "Design a flat rectangular plate, 100 mm long, 60 mm wide, 5 mm thick, with four 6 mm diameter holes, one near each corner.",
        )
        for phrase in phrases:
            req = requirements_from_prompt(phrase)
            self.assertEqual(req["length"], 100)
            self.assertEqual(req["width"], 60)
            self.assertEqual(req["height"], 5)
            self.assertEqual(req["hole_count"], 4)
            self.assertEqual(req["hole_diameter"], 6)
            plate = instruction_from_prompt(phrase)
            self.assertEqual(plate["features"][0]["length"], 100)
            self.assertEqual(plate["features"][0]["width"], 60)
            self.assertEqual(plate["features"][0]["height"], 5)
            holes = [feature for feature in plate["features"] if feature["kind"] == "hole"]
            self.assertEqual(len(holes), 4)
            self.assertTrue(all(abs(feature["radius"] * 2 - 6) < 0.01 for feature in holes))

        bar = instruction_from_prompt("create a 70 by 25 by 8 millimetre bar with two 5-millimetre diameter holes.")
        self.assertEqual(bar["features"][0]["length"], 70)
        self.assertEqual(bar["features"][0]["width"], 25)
        self.assertEqual(bar["features"][0]["height"], 8)
        self.assertEqual(sum(1 for feature in bar["features"] if feature["kind"] == "hole"), 2)

        cylinder = instruction_from_prompt(
            "create a cylinder with a radius of 15 millimetres, a height of 40 millimetres, and a 6-millimetre diameter hole through its centre."
        )
        self.assertEqual(cylinder["features"][0]["radius"], 15)
        self.assertEqual(cylinder["features"][0]["height"], 40)
        hole = next(feature for feature in cylinder["features"] if feature["kind"] == "hole")
        self.assertAlmostEqual(hole["radius"] * 2, 6)

        structured = resolve_instruction(
            "create a plate",
            params={
                "shape": "plate",
                "length": 100,
                "width": 60,
                "thickness": 5,
                "hole_count": 4,
                "hole_diameter": 6,
                "corner_holes": True,
            },
        )
        self.assertEqual(structured["features"][0]["length"], 100)
        self.assertEqual(sum(1 for feature in structured["features"] if feature["kind"] == "hole"), 4)

    def test_unknown_units_and_generated_shapes_are_refused(self):
        with self.assertRaises(CadSchemaError):
            validate_instruction({"name": "box", "units": "inch", "features": []})
        with self.assertRaises(CadSchemaError):
            instruction_from_prompt("print a dragon from this python script")

    def test_a_saved_version_survives_a_new_store(self):
        instruction = instruction_from_prompt("Make a 20 mm cube")
        checked, part = build_instruction(instruction)
        measured = measure_part(part)
        report = validate_geometry(checked, part, measured)
        with tempfile.TemporaryDirectory() as tmp:
            store = CadStore(tmp)
            from cad_build import export_stl_bytes
            stl_path = Path(tmp) / "cube.stl"
            data = export_stl_bytes(part, stl_path)
            saved = store.save_version(checked, measured, report, data)
            self.assertEqual(saved["version"], 1)
            again = CadStore(tmp)
            record = again.load_current_record()
            self.assertEqual(record["dimensions"]["x"], 20)
            self.assertTrue(again.load_stl())
            exported = again.export_current()
            self.assertEqual(exported["name"], "cube-v001.stl")
            thicker = changes_from_prompt("make the height 24", record["instruction"])
            self.assertEqual(thicker["features"][0]["height"], 24)

    def test_the_trusted_agent_saves_modifies_and_exports_an_angled_stand(self):
        import asyncio
        from cad_agent import CadAgent, spoken_cad_result

        with tempfile.TemporaryDirectory() as tmp:
            agent = CadAgent(project_root=tmp)
            built = asyncio.run(agent.generate_prototype("design a professional angled phone stand with a charging cable slot"))
            self.assertIsNotNone(built)
            self.assertEqual(built["format"], "stl")
            self.assertTrue(built["data"])
            self.assertEqual(built["version"], 1)
            self.assertEqual(built["validation"]["printability"]["class"], "preliminary")
            spoken = spoken_cad_result(built)
            self.assertIn("not a guaranteed minimum thickness", spoken)
            self.assertIn("unavailable", spoken)
            self.assertTrue(any(feature.get("center") for feature in built["features"]))
            changed = asyncio.run(agent.iterate_prototype("make the slot width 16"))
            self.assertEqual(changed["version"], 2)
            slot = next(feature for feature in changed["features"] if feature["id"] == "slot")
            self.assertIn("16", slot["label"])
            history = agent.store.history(changed["model_id"])
            self.assertEqual([item["version"] for item in history], [1, 2])
            first = agent.version_payload(changed["model_id"], 1)
            self.assertEqual(first["version"], 1)
            exported = agent.export_current()
            self.assertEqual(exported["name"], "angled-phone-stand-v002.stl")
            self.assertTrue((agent.store.root / "exports" / exported["name"]).is_file())
            restored = CadAgent(project_root=tmp).current_payload()
            self.assertEqual(restored["version"], 2)
            self.assertEqual(restored["model_id"], "angled-phone-stand")
            self.assertEqual(restored["export_name"], "angled-phone-stand-v002.stl")
            self.assertTrue(restored["exported"])
            preview = agent.version_payload(changed["model_id"], 1)
            self.assertEqual(preview["version"], 1)
            self.assertTrue(preview["preview"])
            self.assertEqual(preview["current_version"], 2)
            from_preview = asyncio.run(agent.iterate_prototype(
                "make the slot width 18",
                model_id=changed["model_id"],
                version=1,
            ))
            self.assertIsNotNone(from_preview, agent.last_error)
            self.assertEqual(from_preview["version"], 3)
            slot = next(feature for feature in from_preview["features"] if feature["id"] == "slot")
            self.assertIn("18", slot["label"])
            original = agent.store.load_record(changed["model_id"], 1)
            original_slot = next(feature for feature in original["instruction"]["features"] if feature["id"] == "slot")
            self.assertNotEqual(original_slot["length"], 18)


if __name__ == "__main__":
    unittest.main()
