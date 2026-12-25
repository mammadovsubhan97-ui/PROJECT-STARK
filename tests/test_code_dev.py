import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path

import code_edit
import code_run
from ada import tools
from code_dev import build_plan, final_report
from code_run import sandbox_available
from code_session import CodeSession
from personality import SYSTEM_INSTRUCTION


def fake_git(root, args):
    if args[:1] == ["rev-parse"]:
        return {"code": "ok", "text": "main\n"}
    if args[:1] == ["status"]:
        return {"code": "ok", "text": "## main\n"}
    if args[:1] == ["log"]:
        return {"code": "ok", "text": "abc1234 Add coding workspace\n"}
    return {"code": "rejected", "text": ""}


def run(coro):
    return asyncio.run(coro)


class CodeDevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.tmp.name) / "demo-project"
        self.root.mkdir()
        (self.root / "README.md").write_text("Demo calculator project.\n", encoding="utf-8")
        self.original_app = code_edit.APP_ROOT
        self.original_run_root = code_run.RUN_ROOT
        self.original_backup = code_edit.BACKUP_ROOT
        code_edit.APP_ROOT = Path(self.tmp.name) / "not-the-running-app"
        code_run.RUN_ROOT = Path(self.tmp.name) / "code-runs"
        code_edit.BACKUP_ROOT = Path(self.tmp.name) / "code-backups"
        self.session = CodeSession(git_run=fake_git)

    def tearDown(self):
        self.session.stop_run()
        code_edit.APP_ROOT = self.original_app
        code_run.RUN_ROOT = self.original_run_root
        code_edit.BACKUP_ROOT = self.original_backup
        self.tmp.cleanup()

    def _enable(self, write=True, run_ok=True):
        self.session.grant()
        if write:
            self.session.grant_write()
        if run_ok:
            self.session.grant_run()
        self.session.open_project(str(self.root))

    def _files(self, items):
        return json.dumps(items)

    def test_plan_tools_are_listed_and_do_not_write_or_run(self):
        names = [item["name"] for item in tools[1]["function_declarations"]]
        for name in ("code_plan", "code_plan_status", "code_plan_cancel", "code_plan_report"):
            self.assertIn(name, names)
            self.assertIn(name, SYSTEM_INSTRUCTION)
        plan, error = build_plan("Create a calculator. Then add tests.")
        self.assertFalse(error)
        self.assertGreaterEqual(len(plan["tasks"]), 2)
        self.assertLessEqual(len(plan["tasks"]), 8)
        self._enable(write=False, run_ok=False)
        spoken = self.session.plan_objective("Create a small calculator module and tests.")
        self.assertIn("development plan", spoken.lower())
        self.assertFalse((self.root / "calc.py").exists())
        self.assertIsNone(self.session.run_preview)
        denied = self.session.propose(self._files([{"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"}]))
        self.assertIn("Code writing is off", denied)
        lab = (Path(__file__).resolve().parents[1] / "src" / "components" / "CodingLab.jsx").read_text(encoding="utf-8")
        self.assertIn("DEVELOPMENT", lab)
        self.assertIn("overflow-auto", lab)
        self.assertIn("CODE PREVIEW", lab)
        self.assertNotIn("max-h-[18%]", lab)

    def test_plan_tracks_approved_generation_tests_and_verified_report(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.plan_objective("Create a calculator module and unit tests.")
        inspected = run(self.session.inspect())
        self.assertIn("demo-project", inspected)
        proposed = self.session.propose(self._files([
            {"path": "calc.py", "content": "def add(left, right):\n    return left + right\n"},
            {"path": "main.py", "content": "from calc import add\nprint(add(2, 3))\n"},
        ]))
        self.assertIn("waiting for approval", proposed)
        self.assertFalse((self.root / "calc.py").exists())
        proposal = self.session.proposal
        written = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("verified", written.lower())
        tests = self.session.test_propose(self._files([
            {
                "path": "test_calc.py",
                "content": (
                    "import unittest\nfrom calc import add\n\n"
                    "class CalcTests(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(add(2, 3), 5)\n"
                ),
            }
        ]))
        self.assertIn("waiting for approval", tests)
        proposal = self.session.proposal
        self.session.approve(proposal["id"], proposal["digest"])
        self.session.propose_test_run("test_calc.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        result = self.session.wait_run(12)
        self.assertEqual(result.get("status"), "completed")
        report = self.session.plan_report()
        self.assertIn("verified", report.lower())
        self.assertTrue(self.session.development_report["ok"])
        self.assertEqual(self.session.public_state()["development_plan"]["status"], "completed")
        self.assertEqual(len(self.session.development_report["completed"]), 8)
        self.assertIn("Completed steps: 8", report)

    def test_failed_or_cancelled_plans_are_not_reported_as_success(self):
        self._enable()
        self.session.plan_objective("Create a calculator module and unit tests.")
        incomplete = self.session.plan_report()
        self.assertIn("not", incomplete.lower())
        self.assertFalse(self.session.development_report["ok"])
        self.session.plan_objective("Create a calculator module and unit tests.")
        cancelled = self.session.plan_cancel()
        self.assertIn("cancelled", cancelled)
        report = final_report(self.session.development_plan, {"write_verified": True, "run_verified": True})
        self.assertFalse(report["ok"])
        self.assertEqual(report["status"], "cancelled")

    def test_mixed_source_and_test_proposal_tracks_both_approvals(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.plan_objective("Create a calculator module and unit tests.")
        run(self.session.inspect())
        proposed = self.session.propose(self._files([
            {"path": "calc.py", "content": "def add(left, right):\n    return left + right\n"},
            {
                "path": "test_calc.py",
                "content": (
                    "import unittest\nfrom calc import add\n\n"
                    "class CalcTests(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(add(2, 3), 5)\n"
                ),
            },
        ]))
        self.assertIn("waiting for approval", proposed)
        waiting = {item["kind"]: item["status"] for item in self.session.development_plan["tasks"]}
        self.assertEqual(waiting["propose"], "waiting")
        self.assertEqual(waiting["tests"], "waiting")
        self.assertFalse((self.root / "calc.py").exists())
        proposal = self.session.proposal
        written = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("verified", written.lower())
        approved = {item["kind"]: item["status"] for item in self.session.development_plan["tasks"]}
        self.assertEqual(approved["approve-write"], "completed")
        self.assertEqual(approved["approve-tests"], "completed")
        self.assertEqual(approved["tests"], "completed")
        self.assertTrue(self.session.test_inspect)
        self.assertTrue(any(item.get("path") == "test_calc.py" for item in self.session.test_inspect.get("test_files") or []))
        self.session.propose_test_run("test_calc.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        result = self.session.wait_run(12)
        self.assertEqual(result.get("status"), "completed")
        self.assertEqual(self.session.test_report.get("plan_id"), self.session.development_plan["id"])
        self.assertTrue(self.session.test_report.get("snapshot_match"))
        self.assertTrue(self.session.development_report["ok"])
        self.assertEqual(self.session.development_plan["status"], "completed")
        report = self.session.plan_report()
        self.assertIn("verified", report.lower())

    def test_incomplete_report_does_not_freeze_later_verified_steps(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.plan_objective("Create a calculator module and unit tests.")
        early = self.session.plan_report()
        self.assertIn("incomplete", early.lower())
        self.assertEqual(self.session.development_plan["status"], "active")
        run(self.session.inspect())
        self.session.propose(self._files([
            {"path": "calc.py", "content": "def add(left, right):\n    return left + right\n"},
            {
                "path": "test_calc.py",
                "content": (
                    "import unittest\nfrom calc import add\n\n"
                    "class CalcTests(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(add(2, 3), 5)\n"
                ),
            },
        ]))
        proposal = self.session.proposal
        self.session.approve(proposal["id"], proposal["digest"])
        self.session.propose_test_run("test_calc.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        self.session.wait_run(12)
        self.assertTrue(self.session.development_report["ok"])

    def test_stale_or_foreign_test_results_cannot_verify_the_plan(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.plan_objective("Create a calculator module and unit tests.")
        run(self.session.inspect())
        self.session.propose(self._files([
            {"path": "calc.py", "content": "def add(left, right):\n    return left + right\n"},
            {
                "path": "test_calc.py",
                "content": (
                    "import unittest\nfrom calc import add\n\n"
                    "class CalcTests(unittest.TestCase):\n"
                    "    def test_add(self):\n"
                    "        self.assertEqual(add(2, 3), 5)\n"
                ),
            },
        ]))
        proposal = self.session.proposal
        self.session.approve(proposal["id"], proposal["digest"])
        self.session.propose_test_run("test_calc.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        self.session.wait_run(12)
        self.assertTrue(self.session.development_report["ok"])
        (self.root / "calc.py").write_text("def add(left, right):\n    return left + right + 0\n", encoding="utf-8")
        stale = self.session.plan_report()
        self.assertIn("snapshot", stale.lower())
        self.assertFalse(self.session.development_report["ok"])

    def test_select_keeps_an_already_active_project(self):
        events = []
        self.session.on_state = lambda payload: events.append(payload)
        self._enable()
        spoken = run(self.session.access("select"))
        self.assertIn("active", spoken.lower())
        self.assertIn("kept", spoken.lower())
        self.assertFalse(any(item.get("command") == "select" for item in events))
        self.assertEqual(self.session.name, "demo-project")

    def test_grade_manager_fixture_workflow_requires_verified_evidence(self):
        self.assertTrue(sandbox_available())
        fixture_value = os.environ.get("JARVIS_CODE_TEST_FIXTURE", "").strip()
        if not fixture_value:
            self.skipTest("optional coding fixture is not configured")
        fixture = Path(fixture_value).expanduser()
        if not (fixture / "grade_manager.py").is_file():
            self.skipTest("optional coding fixture is not present")
        self.assertTrue((fixture / "grade_manager.py").is_file())
        self.assertTrue((fixture / "test_grade_manager.py").is_file())
        self.assertTrue((fixture / "test_calculator.py").is_file())
        grade = (fixture / "grade_manager.py").read_text(encoding="utf-8")
        tests = (fixture / "test_grade_manager.py").read_text(encoding="utf-8")
        calculator = (fixture / "calculator.py").read_text(encoding="utf-8")
        calculator_tests = (fixture / "test_calculator.py").read_text(encoding="utf-8")
        (self.root / "grade_manager.py").write_text(grade, encoding="utf-8")
        (self.root / "test_grade_manager.py").write_text(tests, encoding="utf-8")
        (self.root / "calculator.py").write_text(calculator, encoding="utf-8")
        (self.root / "test_calculator.py").write_text(calculator_tests, encoding="utf-8")
        self._enable()
        self.session.plan_objective("Create a grade manager. Then add tests.")
        kinds = [item["kind"] for item in self.session.development_plan["tasks"]]
        self.assertEqual(kinds, ["inspect", "propose", "approve-write", "tests", "approve-tests", "run", "approve-run", "report"])
        run(self.session.inspect())
        inspected = self.session.test_inspect_project()
        self.assertIn("unittest", inspected)
        proposed = self.session.propose(self._files([
            {"path": "grade_manager.py", "content": grade + "\n"},
            {"path": "test_grade_manager.py", "content": tests},
        ]))
        self.assertIn("waiting for approval", proposed)
        self.assertEqual((self.root / "grade_manager.py").read_text(encoding="utf-8"), grade)
        proposal = self.session.proposal
        written = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("verified", written.lower())
        tracked = {item["kind"]: item["status"] for item in self.session.development_plan["tasks"]}
        self.assertEqual(tracked["approve-write"], "completed")
        self.assertEqual(tracked["approve-tests"], "completed")
        self.session.propose_test_run("test_grade_manager.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        grade_result = self.session.wait_run(12)
        self.assertEqual(grade_result.get("status"), "completed")
        self.assertEqual(self.session.test_report.get("passed"), 4)
        self.assertEqual(self.session.test_report.get("plan_id"), self.session.development_plan["id"])
        self.assertTrue(self.session.test_report.get("snapshot_match"))
        self.session.propose_test_run("test_calculator.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        calc_result = self.session.wait_run(12)
        self.assertEqual(calc_result.get("status"), "completed")
        self.assertEqual(self.session.test_report.get("passed"), 7)
        report = self.session.plan_report()
        self.assertIn("verified", report.lower())
        self.assertTrue(self.session.development_report["ok"])
        self.assertEqual(len(self.session.development_report["completed"]), 8)
        self.assertIn("Completed steps: 8", report)
        self.assertEqual(self.session.development_plan["status"], "completed")
        self.assertEqual((fixture / "grade_manager.py").read_text(encoding="utf-8"), grade)

    def test_development_cannot_modify_the_running_application(self):
        self._enable()
        self.session.plan_objective("Change JARVIS itself.")
        code_edit.APP_ROOT = self.root
        refused = self.session.propose(self._files([{"path": "calc.py", "content": "print('no')\n"}]))
        self.assertIn("cannot modify its own application", refused)
        self.assertFalse((self.root / "calc.py").exists())


if __name__ == "__main__":
    unittest.main()
