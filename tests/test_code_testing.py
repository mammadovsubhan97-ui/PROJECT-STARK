import json
import tempfile
import unittest
from pathlib import Path

import code_edit
import code_run
from ada import tools
from code_run import sandbox_available
from code_session import CodeSession
from code_test import inspect_tests, parse_test_result
from personality import SYSTEM_INSTRUCTION


def fake_git(root, args):
    if args[:1] == ["rev-parse"]:
        return {"code": "ok", "text": "main\n"}
    if args[:1] == ["status"]:
        return {"code": "ok", "text": "## main\n"}
    if args[:1] == ["log"]:
        return {"code": "ok", "text": "abc1234 Add coding workspace\n"}
    return {"code": "rejected", "text": ""}


class CodeTestingIntelligenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.tmp.name) / "demo-project"
        self.root.mkdir()
        (self.root / "calc.py").write_text("def add(left, right):\n    return left + right\n", encoding="utf-8")
        (self.root / "calc.js").write_text("export function add(left, right) { return left + right; }\n", encoding="utf-8")
        (self.root / "test_calc.py").write_text(
            "import unittest\n"
            "from calc import add\n\n"
            "class CalcTests(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(add(2, 3), 5)\n"
            "    def test_zero(self):\n"
            "        self.assertEqual(add(0, 0), 0)\n\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n",
            encoding="utf-8",
        )
        (self.root / "calc.test.js").write_text(
            "import test from 'node:test';\n"
            "import assert from 'node:assert/strict';\n"
            "function add(left, right) { return left + right; }\n"
            "test('add', () => { assert.equal(add(2, 3), 5); });\n",
            encoding="utf-8",
        )
        (self.root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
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

    def _enable(self, write=True, run=True):
        self.session.grant()
        if write:
            self.session.grant_write()
        if run:
            self.session.grant_run()
        self.session.open_project(str(self.root))

    def _files(self, path, content):
        return json.dumps([{"path": path, "content": content}])

    def _approve_run(self):
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        return self.session.wait_run(12)

    def test_tools_frameworks_and_missing_coverage_are_reported(self):
        names = [item["name"] for item in tools[1]["function_declarations"]]
        for name in ("code_test_inspect", "code_test_propose", "code_test_run", "code_test_status"):
            self.assertIn(name, names)
            self.assertIn(name, SYSTEM_INSTRUCTION)
        self._enable(write=False, run=False)
        spoken = self.session.test_inspect_project()
        self.assertIn("unittest", spoken)
        self.assertIn("node:test", spoken)
        self.assertIn("pytest", spoken)
        report = inspect_tests(self.root)
        self.assertIn("unittest", report["frameworks"])
        self.assertTrue(any(item["path"] == "test_calc.py" for item in report["test_files"]))
        lab = (Path(__file__).resolve().parents[1] / "src" / "components" / "CodingLab.jsx").read_text(encoding="utf-8")
        self.assertIn("TESTING", lab)
        self.assertIn("INSPECT TESTS", lab)
        self.assertIn("passed", lab)

    def test_python_and_javascript_tests_run_in_the_sandbox(self):
        self.assertTrue(sandbox_available())
        self._enable()
        proposed = self.session.propose_test_run("test_calc.py")
        self.assertIn("waiting for approval", proposed)
        self.assertEqual(self.session.run_preview["kind"], "test")
        self.assertIn("unittest", self.session.run_preview["arguments"])
        result = self._approve_run()
        self.assertEqual(result.get("status"), "completed")
        self.assertEqual(result.get("exit_code"), 0)
        report = self.session.test_report
        self.assertEqual(report["status"], "passed")
        self.assertGreaterEqual(report["passed"], 2)
        self.assertEqual(report["failed"], 0)
        self.assertGreater(report["duration_ms"], 0)
        status = self.session.test_status()
        self.assertIn("passed", status)
        js = self.session.propose_test_run("calc.test.js")
        self.assertIn("waiting for approval", js)
        self.assertEqual(self.session.run_preview["arguments"][0], "--test")
        js_result = self._approve_run()
        self.assertEqual(js_result.get("status"), "completed")
        self.assertEqual(self.session.test_report["status"], "passed")
        self.assertGreaterEqual(self.session.test_report["passed"], 1)

    def test_failures_use_verified_evidence_and_weakened_tests_are_refused(self):
        self.assertTrue(sandbox_available())
        (self.root / "test_calc.py").write_text(
            "import unittest\n"
            "from calc import add\n\n"
            "class CalcTests(unittest.TestCase):\n"
            "    def test_add(self):\n"
            "        self.assertEqual(add(2, 3), 6)\n",
            encoding="utf-8",
        )
        self._enable()
        self.session.propose_test_run("test_calc.py")
        result = self._approve_run()
        self.assertEqual(result.get("status"), "program-error")
        report = parse_test_result(result)
        self.assertEqual(report["status"], "failed")
        self.assertGreaterEqual(report["failed"], 1)
        spoken = self.session.test_status()
        self.assertIn("AssertionError", spoken)
        self.assertIn("Do not weaken a test", spoken)
        denied = self.session.test_propose(
            self._files("test_calc.py", "import unittest\n\nclass CalcTests(unittest.TestCase):\n    def test_add(self):\n        return None\n")
        )
        self.assertIn("weaken", denied)
        self.assertIn("assertEqual", (self.root / "test_calc.py").read_text(encoding="utf-8"))

    def test_test_writes_and_runs_keep_existing_approvals(self):
        self._enable(write=False, run=False)
        denied_write = self.session.test_propose(self._files("test_new.py", "import unittest\n"))
        self.assertIn("Code writing is off", denied_write)
        denied_run = self.session.propose_test_run("test_calc.py")
        self.assertIn("Code execution is off", denied_run)
        self.session.grant_write()
        proposed = self.session.test_propose(
            self._files(
                "test_new.py",
                "import unittest\nfrom calc import add\n\nclass NewTests(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(1, 1), 2)\n",
            )
        )
        self.assertIn("waiting for approval", proposed)
        self.assertFalse((self.root / "test_new.py").exists())
        sibling = self.root / "calc.py"
        self.assertIn("return left + right", sibling.read_text(encoding="utf-8"))

    def test_regression_tests_can_rerun_after_an_approved_repair(self):
        self.assertTrue(sandbox_available())
        (self.root / "calc.py").write_text("def add(left, right):\n    return left - right\n", encoding="utf-8")
        self._enable()
        self.session.propose_test_run("test_calc.py")
        failed = self._approve_run()
        self.assertEqual(failed.get("status"), "program-error")
        self.assertEqual(self.session.test_report["status"], "failed")
        proposed = self.session.propose(self._files("calc.py", "def add(left, right):\n    return left + right\n"))
        self.assertIn("waiting for approval", proposed)
        proposal = self.session.proposal
        written = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("verified", written.lower())
        self.session.propose_test_run("test_calc.py")
        rerun = self._approve_run()
        self.assertEqual(rerun.get("status"), "completed")
        self.assertEqual(self.session.test_report["status"], "passed")
        self.assertGreaterEqual(self.session.test_report["passed"], 2)


if __name__ == "__main__":
    unittest.main()
