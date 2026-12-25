import json
import tempfile
import unittest
from pathlib import Path

import code_edit
import code_run
from code_policy import blocked_file
from code_run import build_run_preview, execute_preview, sandbox_available
from code_session import CodeSession
from path_guard import PathAccessError, confine


def fake_git(root, args):
    if args[:1] == ["rev-parse"]:
        return {"code": "ok", "text": "main\n"}
    if args[:1] == ["status"]:
        return {"code": "ok", "text": "## main\n"}
    if args[:1] == ["log"]:
        return {"code": "ok", "text": "abc1234 Add coding workspace\n"}
    return {"code": "rejected", "text": ""}


class CodeStabilizationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.tmp.name) / "demo-project"
        self.root.mkdir()
        (self.root / "hello.py").write_text("print('hello-run')\n", encoding="utf-8")
        (self.root / "calc.py").write_text("def add(left, right):\n    return left + right\n", encoding="utf-8")
        (self.root / "use_calc.py").write_text("from calc import add\nprint(add(2, 3))\n", encoding="utf-8")
        (self.root / "runtime.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
        (self.root / "network.py").write_text(
            "import socket\ns = socket.socket()\ns.settimeout(1)\ns.connect(('1.1.1.1', 80))\nprint('network-ok')\n",
            encoding="utf-8",
        )
        (self.root / ".env").write_text("TOKEN=super-secret\n", encoding="utf-8")
        (Path(self.tmp.name) / "outside-secret.txt").write_text("outside-secret\n", encoding="utf-8")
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

    def test_path_protection_sensitive_files_and_sandbox_hold(self):
        self.assertTrue(blocked_file(".env"))
        with self.assertRaises(PathAccessError):
            confine(self.root, "../outside-secret.txt")
        self._enable()
        denied = self.session.propose(self._files(".env", "TOKEN=changed\n"))
        self.assertTrue("private" in denied or "not a source" in denied or "not allowed" in denied)
        self.assertEqual((self.root / ".env").read_text(encoding="utf-8"), "TOKEN=super-secret\n")
        self.assertTrue(sandbox_available())
        preview, error = build_run_preview(self.root, "network.py")
        self.assertFalse(error)
        result = execute_preview(self.root, preview, preview["id"], preview["digest"])
        self.assertNotEqual(result.get("status"), "completed")
        self.assertNotIn("network-ok", result.get("stdout") or "")
        sibling, sibling_error = build_run_preview(self.root, "use_calc.py")
        self.assertFalse(sibling_error)
        ran = execute_preview(self.root, sibling, sibling["id"], sibling["digest"])
        self.assertEqual(ran.get("status"), "completed")
        self.assertIn("5", ran.get("stdout") or "")

    def test_revocation_cancellation_stale_approval_backup_and_undo(self):
        self._enable()
        proposed = self.session.propose(self._files("hello.py", "print('changed')\n"))
        self.assertIn("waiting for approval", proposed)
        proposal = dict(self.session.proposal)
        (self.root / "hello.py").write_text("print('owner-edit')\n", encoding="utf-8")
        stale = self.session.approve(proposal["id"], proposal["digest"])
        self.assertTrue("changed" in stale.lower() or "stale" in stale.lower() or "match" in stale.lower() or "not" in stale.lower())
        self.assertEqual((self.root / "hello.py").read_text(encoding="utf-8"), "print('owner-edit')\n")
        (self.root / "hello.py").write_text("print('hello-run')\n", encoding="utf-8")
        proposed = self.session.propose(self._files("hello.py", "print('changed')\n"))
        proposal = self.session.proposal
        written = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("verified", written.lower())
        undone = self.session.undo(proposal["id"])
        self.assertIn("hello-run", (self.root / "hello.py").read_text(encoding="utf-8"))
        self.assertTrue(undone)
        self.session.propose_run("hello.py")
        preview = dict(self.session.run_preview)
        self.session.revoke_run()
        blocked = self.session.approve_run(preview["id"], preview["digest"])
        self.assertIn("Code execution is off", blocked)
        self.session.grant_run()
        self.session.plan_objective("Create a calculator module and unit tests.")
        self.session.plan_cancel()
        self.assertEqual(self.session.development_plan["status"], "cancelled")
        self.session.revoke_write()
        denied = self.session.propose(self._files("hello.py", "print('nope')\n"))
        self.assertIn("Code writing is off", denied)

    def test_repair_panel_sync_loop_bound_and_truthful_reports(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.propose_run("runtime.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        failed = self.session.wait_run(12)
        self.assertEqual(failed.get("status"), "program-error")
        self.session.debug_analyze()
        proposed = self.session.debug_repair(self._files("runtime.py", "print('fixed')\n"))
        self.assertIn("waiting for approval", proposed)
        proposal = self.session.proposal
        self.session.approve(proposal["id"], proposal["digest"])
        self.assertEqual(self.session.public_state()["debug_report"]["repair_status"], "applied-unverified")
        second = self.session.debug_repair(self._files("runtime.py", "print('again')\n"))
        self.assertIn("already proposed", second)
        self.session.propose_run("runtime.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        rerun = self.session.wait_run(12)
        self.assertEqual(rerun.get("status"), "completed")
        panel = self.session.public_state()["debug_report"]
        self.assertEqual(panel["repair_status"], "verified")
        self.assertTrue(panel["verification"]["ok"])
        self.session.plan_objective("Create a calculator module and unit tests.")
        early = self.session.plan_report()
        self.assertIn("not", early.lower())
        self.assertFalse(self.session.development_report["ok"])
        lab = (Path(__file__).resolve().parents[1] / "src" / "components" / "CodingLab.jsx").read_text(encoding="utf-8")
        self.assertIn("DEBUGGING", lab)
        self.assertIn("TESTING", lab)
        self.assertIn("DEVELOPMENT", lab)
        self.assertIn("repair_status", lab)


if __name__ == "__main__":
    unittest.main()
