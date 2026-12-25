import os
import tempfile
import time
import unittest
from pathlib import Path

import code_edit
import code_run
from ada import tools
from code_policy import is_code_run_stop
from code_run import build_run_preview, execute_preview, sandbox_available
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


class CodeExecutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.tmp.name) / "demo-project"
        self.root.mkdir()
        (self.root / "hello.py").write_text("print('hello-run')\n", encoding="utf-8")
        (self.root / "hello.js").write_text("console.log('hello-js')\n", encoding="utf-8")
        (self.root / "fail.py").write_text("raise RuntimeError('boom')\n", encoding="utf-8")
        (self.root / "sleep.py").write_text("import time\ntime.sleep(30)\nprint('late')\n", encoding="utf-8")
        (self.root / "leak_print.py").write_text(
            "print('AIza' + 'SyDummySecretValue1234567890abcd')\n",
            encoding="utf-8",
        )
        (self.root / "escape.py").write_text(
            "from pathlib import Path\n"
            f"print(Path({str(Path(self.tmp.name) / 'outside-secret.txt')!r}).read_text())\n",
            encoding="utf-8",
        )
        (self.root / "network.py").write_text(
            "import socket\n"
            "s = socket.socket()\n"
            "s.settimeout(1)\n"
            "s.connect(('1.1.1.1', 80))\n"
            "print('network-ok')\n",
            encoding="utf-8",
        )
        (self.root / "index.html").write_text("<h1>Clock</h1>\n", encoding="utf-8")
        (self.root / "style.css").write_text("h1 { color: cyan; }\n", encoding="utf-8")
        (self.root / "script.js").write_text("document.title = 'Clock';\n", encoding="utf-8")
        (self.root / ".env").write_text("TOKEN=super-secret\n", encoding="utf-8")
        (Path(self.tmp.name) / "outside-secret.txt").write_text("outside-secret\n", encoding="utf-8")
        self.original_app = code_edit.APP_ROOT
        self.original_run_root = code_run.RUN_ROOT
        code_edit.APP_ROOT = Path(self.tmp.name) / "not-the-running-app"
        code_run.RUN_ROOT = Path(self.tmp.name) / "code-runs"
        self.session = CodeSession(git_run=fake_git)

    def tearDown(self):
        self.session.stop_run()
        code_edit.APP_ROOT = self.original_app
        code_run.RUN_ROOT = self.original_run_root
        self.tmp.cleanup()

    def _enable(self, run=True):
        self.session.grant()
        if run:
            self.session.grant_run()
        self.session.open_project(str(self.root))

    def _approve_run(self):
        preview = self.session.run_preview
        message = self.session.approve_run(preview["id"], preview["digest"])
        self.session.wait_run(12)
        return message

    def test_run_defaults_to_deny_and_tools_are_listed(self):
        names = [item["name"] for item in tools[1]["function_declarations"]]
        self.assertIn("code_run", names)
        self.assertIn("code_preview_site", names)
        self.assertNotIn("code_execute", names)
        self.assertIn("code_run", SYSTEM_INSTRUCTION)
        self.assertTrue(is_code_run_stop("please stop running code"))
        self.assertFalse(self.session.run_authorized)
        self.session.grant()
        self.session.open_project(str(self.root))
        denied = self.session.propose_run("hello.py")
        self.assertIn("Code execution is off", denied)
        self.assertIsNone(self.session.run_preview)

    def test_approval_is_bound_to_command_and_source_snapshot(self):
        self.assertTrue(sandbox_available())
        self._enable()
        proposed = self.session.propose_run("hello.py")
        self.assertIn("waiting for approval", proposed)
        self.assertIn("Nothing was run", proposed)
        preview = self.session.run_preview
        self.assertTrue(preview["interpreter"])
        self.assertEqual(preview["path"], "hello.py")
        stale = self.session.approve_run(preview["id"], "0" * 64)
        self.assertIn("does not match", stale)
        self.assertIsNone(self.session.run_output)
        (self.root / "hello.py").write_text("print('changed')\n", encoding="utf-8")
        changed = self.session.approve_run(preview["id"], preview["digest"])
        self.assertIn("running", changed.lower())
        result = self.session.wait_run(12)
        self.assertEqual(result.get("status"), "stale")
        self.assertNotIn("hello-run", result.get("stdout") or "")

    def test_python_and_javascript_run_only_after_approval(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.propose_run("hello.py")
        self.assertIsNone(self.session.run_output)
        self._approve_run()
        result = self.session.run_output
        self.assertEqual(result.get("status"), "completed")
        self.assertIn("hello-run", result.get("stdout") or "")
        self.assertEqual(result.get("exit_code"), 0)
        self.session.propose_run("hello.js")
        self._approve_run()
        js = self.session.run_output
        self.assertEqual(js.get("status"), "completed")
        self.assertIn("hello-js", js.get("stdout") or "")

    def test_sandbox_blocks_outside_files_and_network(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.propose_run("escape.py")
        self._approve_run()
        escaped = self.session.run_output
        self.assertNotEqual(escaped.get("status"), "completed")
        self.assertNotIn("outside-secret", escaped.get("stdout") or "")
        self.session.propose_run("network.py")
        self._approve_run()
        networked = self.session.run_output
        self.assertNotEqual(networked.get("status"), "completed")
        self.assertNotIn("network-ok", networked.get("stdout") or "")

    def test_timeout_cancellation_and_revocation_stop_the_process(self):
        self.assertTrue(sandbox_available())
        preview, error = build_run_preview(self.root, "sleep.py", timeout_s=1)
        self.assertFalse(error)
        timed = execute_preview(self.root, preview, preview["id"], preview["digest"])
        self.assertEqual(timed.get("status"), "timeout")
        self._enable()
        self.session.propose_run("sleep.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        time.sleep(0.3)
        stopped = self.session.stop_run()
        self.assertIn("cancelled", stopped.lower())
        result = self.session.wait_run(5)
        self.assertIn(result.get("status"), {"cancelled", "timeout", "program-error"})
        self.assertNotIn("late", result.get("stdout") or "")
        self.session.propose_run("sleep.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        time.sleep(0.3)
        self.session.revoke_run()
        result = self.session.wait_run(5)
        self.assertFalse(self.session.run_authorized)
        self.assertNotIn("late", (result or {}).get("stdout") or "")

    def test_secrets_are_filtered_and_errors_are_reported(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.propose_run("leak_print.py")
        self._approve_run()
        secret = self.session.run_output
        self.assertNotIn("AIzaSyDummySecretValue1234567890abcd", secret.get("stdout") or "")
        self.session.propose_run("fail.py")
        self._approve_run()
        failed = self.session.run_output
        self.assertEqual(failed.get("status"), "program-error")
        self.assertNotEqual(failed.get("exit_code"), 0)
        self.assertIn("RuntimeError", failed.get("stderr") or "")
        workspace = code_run._prepare_workspace(self.root, "secret-check")
        self.assertFalse((workspace / ".env").exists())
        self.assertTrue((workspace / "hello.py").exists())

    def test_completion_is_published_and_follow_up_uses_verified_result(self):
        self.assertTrue(sandbox_available())
        published = []
        notices = []

        def on_state(payload):
            published.append(payload)

        self.session.on_state = on_state
        self.session.on_run_complete = notices.append
        self._enable()
        self.session.propose_run("hello.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        running = [item for item in published if (item.get("run_output") or {}).get("status") == "running"]
        self.assertTrue(running)
        self.assertTrue(running[-1].get("executing"))
        self.assertEqual(running[-1]["run_output"].get("id"), preview["id"])
        result = self.session.wait_run(12)
        self.assertEqual(result.get("status"), "completed")
        self.assertIn("hello-run", result.get("stdout") or "")
        completed = [item for item in published if (item.get("run_output") or {}).get("status") == "completed"]
        self.assertTrue(completed)
        self.assertEqual(completed[-1]["run_output"].get("id"), preview["id"])
        self.assertGreater(completed[-1]["seq"], running[-1]["seq"])
        self.assertTrue(notices)
        self.assertIn("hello-run", notices[-1])
        report = self.session.last_run_report()
        self.assertIn("completed", report)
        self.assertIn("hello-run", report)
        self.assertNotIn("waiting for approval", report)

    def test_stale_running_state_cannot_replace_a_finished_run(self):
        self.assertTrue(sandbox_available())
        self._enable()
        self.session.propose_run("hello.py")
        preview = dict(self.session.run_preview)
        self.session.approve_run(preview["id"], preview["digest"])
        finished = self.session.wait_run(12)
        self.assertEqual(finished.get("status"), "completed")
        self.session._finish_run(preview, {
            "status": "running",
            "message": "The approved program is running.",
            "stdout": "",
            "stderr": "",
            "exit_code": None,
            "duration_ms": 0,
            "process_state": "running",
        })
        self.assertEqual(self.session.run_output.get("status"), "completed")
        self.assertIn("hello-run", self.session.run_output.get("stdout") or "")

    def test_timeout_and_cancel_publish_a_terminal_state(self):
        self.assertTrue(sandbox_available())
        published = []
        self.session.on_state = published.append
        self._enable()
        self.session.propose_run("sleep.py")
        preview = self.session.run_preview
        self.session.approve_run(preview["id"], preview["digest"])
        time.sleep(0.3)
        self.session.stop_run()
        result = self.session.wait_run(5)
        self.assertEqual(result.get("status"), "cancelled")
        self.assertTrue(any((item.get("run_output") or {}).get("status") == "cancelled" for item in published))
        preview, error = build_run_preview(self.root, "sleep.py", timeout_s=1)
        self.assertFalse(error)
        timed = execute_preview(self.root, preview, preview["id"], preview["digest"])
        self.assertEqual(timed.get("status"), "timeout")
        self.assertIsNotNone(timed.get("duration_ms"))

    def test_unauthorized_shell_and_protected_execution_are_refused(self):
        self._enable(run=False)
        denied = self.session.propose_run("hello.py")
        self.assertIn("Code execution is off", denied)
        self.session.grant_run()
        injected = self.session.propose_run("hello.py; rm -rf /")
        self.assertIn("not allowed", injected)
        refused = self.session.propose_run("../outside-secret.txt")
        self.assertTrue("leaves the approved project" in refused or "not allowed" in refused)
        code_edit.APP_ROOT = self.original_app
        preview, error = build_run_preview(self.original_app, "backend/ada.py")
        self.assertTrue(error)
        self.assertIsNone(preview)
        code_edit.APP_ROOT = Path(self.tmp.name) / "not-the-running-app"
        site = self.session.propose_site("index.html")
        self.assertIn("waiting for approval", site)
        self._approve_run()
        self.assertIn("Clock", self.session.website_preview)
        self.assertIn("Content-Security-Policy", self.session.website_preview)
        self.assertTrue(self.session.website_preview_id)
        self.assertEqual(self.session.preview_document(self.session.website_preview_id), self.session.website_preview)
        self.assertEqual(self.session.preview_document("other-id"), "")
        self.session.revoke_run()
        blocked = self.session.propose_run("hello.py")
        self.assertIn("Code execution is off", blocked)

    def test_multifile_website_preview_keeps_markup_css_and_script(self):
        (self.root / "index.html").write_text(
            "<!DOCTYPE html><html><head>"
            "<link rel=\"stylesheet\" href=\"style.css\">"
            "</head><body>"
            "<div class=\"clock-container\"><span id=\"hours\">00</span>"
            "<button id=\"toggle-format\">Toggle 24h/12h</button></div>"
            "<script src=\"script.js\"></script>"
            "<script src=\"https://example.com/remote.js\"></script>"
            "</body></html>\n",
            encoding="utf-8",
        )
        (self.root / "style.css").write_text("body { background-color: #0a0a1a; color: #00ffcc; }\n", encoding="utf-8")
        (self.root / "script.js").write_text("document.getElementById('hours').textContent = '12';\n", encoding="utf-8")
        self._enable()
        proposed = self.session.propose_site("index.html")
        self.assertIn("waiting for approval", proposed)
        self._approve_run()
        preview = self.session.website_preview
        self.assertIn("clock-container", preview)
        self.assertIn("</div>", preview)
        self.assertIn("</span>", preview)
        self.assertNotIn("<\\/div>", preview)
        self.assertIn("background-color: #0a0a1a", preview)
        self.assertIn("textContent = '12'", preview)
        self.assertNotIn('href="style.css"', preview)
        self.assertNotIn('src="script.js"', preview)
        self.assertNotIn("https://example.com/remote.js", preview)
        self.assertIn("Content-Security-Policy", preview)
        self.assertIn("default-src 'none'", preview)
        lab = (Path(__file__).resolve().parents[1] / "src" / "components" / "CodingLab.jsx").read_text(encoding="utf-8")
        self.assertIn('sandbox="allow-scripts"', lab)
        self.assertNotIn("allow-same-origin", lab)
        self.assertNotIn("srcDoc=", lab)
        self.assertIn("/code-preview/", lab)
        policy = (Path(__file__).resolve().parents[1] / "cspPolicy.js").read_text(encoding="utf-8")
        self.assertIn("script-src 'self' 'wasm-unsafe-eval'", policy)
        self.assertNotIn("script-src 'self' 'unsafe-inline'", policy)
        self.assertIn("frame-src http://localhost:8000 http://127.0.0.1:8000", policy)
        electron = (Path(__file__).resolve().parents[1] / "electron" / "main.js").read_text(encoding="utf-8")
        self.assertIn("code-preview", electron)
        self.assertIn("script-src 'unsafe-inline'", electron)


if __name__ == "__main__":
    unittest.main()
