import json
import os
import tempfile
import unittest
from pathlib import Path

import code_edit
from ada import tools
from code_policy import is_code_write_stop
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


class CodeGenerationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.tmp.name) / "demo-project"
        self.root.mkdir()
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text("def greet(name):\n    return name\n", encoding="utf-8")
        (self.root / "src" / "app.js").write_text("export function greet(name) { return name; }\n", encoding="utf-8")
        (self.root / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
        (self.root / "package.json").write_text(
            '{"name":"demo","dependencies":{"react":"18.2.0","electron":"28.0.0","vite":"5.0.0"}}\n',
            encoding="utf-8",
        )
        (self.root / ".env").write_text("TOKEN=super-secret\n", encoding="utf-8")
        (self.root / "secrets.json").write_text('{"password":"hunter2"}\n', encoding="utf-8")
        self.backup_root = Path(self.tmp.name) / "code-backups"
        self.original_app = code_edit.APP_ROOT
        self.original_backup = code_edit.BACKUP_ROOT
        code_edit.APP_ROOT = Path(self.tmp.name) / "not-the-running-app"
        code_edit.BACKUP_ROOT = self.backup_root
        self.session = CodeSession(git_run=fake_git)

    def tearDown(self):
        code_edit.APP_ROOT = self.original_app
        code_edit.BACKUP_ROOT = self.original_backup
        self.tmp.cleanup()

    def _enable(self, write=True):
        self.session.grant()
        if write:
            self.session.grant_write()
        self.session.open_project(str(self.root))

    def _files(self, path, content):
        return json.dumps([{"path": path, "content": content}])

    def _approve(self):
        proposal = self.session.proposal
        return self.session.approve(proposal["id"], proposal["digest"])

    def test_code_write_defaults_to_deny_and_propose_does_not_write(self):
        names = [item["name"] for item in tools[1]["function_declarations"]]
        self.assertIn("code_propose", names)
        self.assertNotIn("code_apply", names)
        self.assertIn("Coding access is read-only", SYSTEM_INSTRUCTION)
        self.assertIn("do not call write_python_file", SYSTEM_INSTRUCTION.lower())
        self.assertIn("standalone Python program", SYSTEM_INSTRUCTION)
        self.assertTrue(is_code_write_stop("please stop writing code"))
        self.assertFalse(self.session.write_authorized)
        self.session.grant()
        self.session.open_project(str(self.root))
        denied = self.session.propose(self._files("src/new.py", "def hello():\n    return 1\n"))
        self.assertIn("Code writing is off", denied)
        self.assertFalse((self.root / "src" / "new.py").exists())
        self.session.grant_write()
        proposed = self.session.propose(self._files("src/new.py", "def hello():\n    return 1\n"))
        self.assertIn("waiting for approval", proposed)
        self.assertIn("Nothing was written", proposed)
        self.assertFalse((self.root / "src" / "new.py").exists())
        self.assertEqual(self.session.public_state()["proposal"]["files"][0]["path"], "src/new.py")

    def test_approval_applies_only_to_the_exact_reviewed_change_set(self):
        self._enable()
        original = (self.root / "src" / "app.py").read_text(encoding="utf-8")
        proposed = self.session.propose(self._files("src/app.py", "def greet(name):\n    return name.upper()\n"))
        self.assertIn("src/app.py", proposed)
        proposal = self.session.proposal
        wrong_id = self.session.approve("not-the-preview", proposal["digest"])
        self.assertIn("does not match", wrong_id)
        wrong_digest = self.session.approve(proposal["id"], "0" * 64)
        self.assertIn("does not match", wrong_digest)
        self.assertEqual((self.root / "src" / "app.py").read_text(encoding="utf-8"), original)
        self.session.proposal["files"][0]["content"] = "def greet(name):\n    return 'changed'\n"
        altered = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("altered", altered)
        self.assertEqual((self.root / "src" / "app.py").read_text(encoding="utf-8"), original)
        self.session.proposal["files"][0]["content"] = "def greet(name):\n    return name.upper()\n"
        written = self._approve()
        self.assertIn("written and verified", written)
        self.assertIn("return name.upper()", (self.root / "src" / "app.py").read_text(encoding="utf-8"))

    def test_stale_file_after_preview_is_not_overwritten(self):
        self._enable()
        self.session.propose(self._files("src/app.py", "def greet(name):\n    return name.upper()\n"))
        (self.root / "src" / "app.py").write_text("def greet(name):\n    return name.lower()\n", encoding="utf-8")
        result = self._approve()
        self.assertIn("changed after the preview", result)
        self.assertIn("return name.lower()", (self.root / "src" / "app.py").read_text(encoding="utf-8"))

    def test_backup_restoration_and_unrelated_later_edits(self):
        self._enable()
        original = (self.root / "src" / "app.py").read_text(encoding="utf-8")
        self.session.propose(self._files("src/app.py", "def greet(name):\n    return name.upper()\n"))
        self._approve()
        restored = self.session.undo(self.session.last_write["id"])
        self.assertIn("undone", restored)
        self.assertEqual((self.root / "src" / "app.py").read_text(encoding="utf-8"), original)
        self.session.propose(self._files("src/hello.py", "def hello():\n    return 1\n"), json.dumps(["lib"]))
        self._approve()
        self.assertTrue((self.root / "src" / "hello.py").is_file())
        self.assertTrue((self.root / "lib").is_dir())
        created_undo = self.session.undo(self.session.last_write["id"])
        self.assertIn("undone", created_undo)
        self.assertFalse((self.root / "src" / "hello.py").exists())
        self.assertFalse((self.root / "lib").exists())
        self.session.propose(self._files("src/app.py", "def greet(name):\n    return name.title()\n"))
        self._approve()
        (self.root / "src" / "app.py").write_text("def greet(name):\n    return 'owner edit'\n", encoding="utf-8")
        blocked = self.session.undo(self.session.last_write["id"])
        self.assertIn("did not overwrite", blocked)
        self.assertIn("owner edit", (self.root / "src" / "app.py").read_text(encoding="utf-8"))

    def test_path_traversal_and_symlink_writes_are_rejected(self):
        self._enable()
        outside = Path(self.tmp.name) / "outside.py"
        outside.write_text("leak = 1\n", encoding="utf-8")
        traversal = self.session.propose(self._files("../outside.py", "leak = 2\n"))
        self.assertIn("leaves the approved project", traversal)
        self.assertEqual(outside.read_text(encoding="utf-8"), "leak = 1\n")
        link = self.root / "src" / "escape.py"
        os.symlink(outside, link)
        escaped = self.session.propose(self._files("src/escape.py", "leak = 3\n"))
        self.assertTrue(
            "symlink" in escaped or "protected" in escaped or "leaves the approved project" in escaped
        )
        self.assertEqual(outside.read_text(encoding="utf-8"), "leak = 1\n")

    def test_sensitive_files_and_secret_content_are_not_written(self):
        self._enable()
        env = self.session.propose(self._files(".env", "TOKEN=other\n"))
        self.assertIn("private or not a source file", env)
        self.assertEqual((self.root / ".env").read_text(encoding="utf-8"), "TOKEN=super-secret\n")
        secret = self.session.propose(self._files("secrets.json", '{"password":"other"}\n'))
        self.assertIn("private or not a source file", secret)
        content = self.session.propose(self._files("src/config.py", "password = hunter2\n"))
        self.assertIn("private or not a source file", content)
        self.assertFalse((self.root / "src" / "config.py").exists())

    def test_revocation_and_project_change_invalidate_pending_approval(self):
        self._enable()
        self.session.propose(self._files("src/new.py", "def hello():\n    return 1\n"))
        proposal = dict(self.session.proposal)
        self.session.revoke_write()
        self.assertIsNone(self.session.proposal)
        denied = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("Code writing is off", denied)
        self.assertFalse((self.root / "src" / "new.py").exists())
        self.session.grant_write()
        self.session.propose(self._files("src/new.py", "def hello():\n    return 1\n"))
        proposal = dict(self.session.proposal)
        other = Path(self.tmp.name) / "other-project"
        other.mkdir()
        (other / "main.py").write_text("print('other')\n", encoding="utf-8")
        self.session.open_project(str(other))
        self.assertIsNone(self.session.proposal)
        stale = self.session.approve(proposal["id"], proposal["digest"])
        self.assertIn("does not match", stale)
        self.assertFalse((self.root / "src" / "new.py").exists())
        self.session.propose(self._files("main.py", "print('changed')\n"))
        self.session.revoke()
        self.assertIsNone(self.session.proposal)
        self.assertFalse(self.session.write_authorized)

    def test_running_application_and_security_files_are_protected(self):
        code_edit.APP_ROOT = self.root
        self._enable()
        original = (self.root / "src" / "app.py").read_text(encoding="utf-8")
        refused = self.session.propose(self._files("src/app.py", "def greet(name):\n    return 'nope'\n"))
        self.assertIn("cannot modify its own application", refused)
        self.assertEqual((self.root / "src" / "app.py").read_text(encoding="utf-8"), original)

    def test_inspect_reports_multiple_verified_languages_and_frameworks(self):
        self._enable(write=False)
        inspect = self.session._inspect_text()
        self.assertIn("Python", inspect)
        self.assertIn("JavaScript", inspect)
        self.assertIn("Flask", inspect)
        self.assertIn("React", inspect)
        self.assertIn("Electron", inspect)
        self.assertIn("Vite", inspect)
        state = self.session.public_state()
        self.assertIn("Python", state["languages"])
        self.assertIn("JavaScript", state["languages"])
        self.assertIn("React", state["frameworks"])
        self.assertTrue(state["read_only"])

    def test_active_coding_lab_routes_python_writes_to_the_requested_file(self):
        self.assertFalse(self.session.coding_lab_owns_writes())
        self._enable()
        self.assertTrue(self.session.coding_lab_owns_writes())
        (self.root / "calculator.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        proposed = self.session.propose_python(
            "calculator.py",
            "def add(a, b):\n    return a + b\n\ndef square_root(value):\n    return value ** 0.5\n",
        )
        self.assertIn("waiting for approval", proposed)
        self.assertIn("demo-project", proposed)
        self.assertIn("calculator.py", proposed)
        self.assertIn("Nothing was written", proposed)
        self.assertNotIn("calculator_3.py", proposed)
        self.assertNotIn("was saved", proposed)
        self.assertEqual(self.session.proposal["files"][0]["path"], "calculator.py")
        self.assertIn("square_root", self.session.proposal["files"][0]["content"])
        self.assertIn("square_root", self.session.proposal["files"][0]["diff"])
        self.assertEqual((self.root / "calculator.py").read_text(encoding="utf-8"), "def add(a, b):\n    return a + b\n")
        self.assertFalse((self.root / "calculator_3.py").exists())

    def test_denied_coding_lab_write_does_not_use_the_legacy_python_writer(self):
        self.session.grant()
        self.session.open_project(str(self.root))
        denied = self.session.propose_python("calculator.py", "def add(a, b):\n    return a + b\n")
        self.assertIn("Code writing is off", denied)
        self.assertIn("standalone Python writer was not used", denied)
        self.assertIsNone(self.session.proposal)
        self.assertFalse((self.root / "calculator.py").exists())
        self.session.revoke()
        self.assertFalse(self.session.coding_lab_owns_writes())

    def test_multi_file_preview_keeps_every_file_and_the_complete_diff(self):
        self._enable()
        files = json.dumps([
            {"path": "index.html", "content": "<!doctype html>\n<title>Clock</title>\n"},
            {"path": "style.css", "content": "body { color: cyan; }\n"},
            {"path": "script.js", "content": "console.log('clock');\n"},
        ])
        proposed = self.session.propose(files)
        self.assertIn("index.html", proposed)
        self.assertIn("style.css", proposed)
        self.assertIn("script.js", proposed)
        self.assertIn("Nothing was written", proposed)
        preview = self.session.public_state()["proposal"]
        self.assertEqual(preview["workspace"], "demo-project")
        self.assertEqual([item["path"] for item in preview["files"]], ["index.html", "style.css", "script.js"])
        for item in preview["files"]:
            self.assertTrue(item["diff"])
            self.assertIn(item["path"].split(".")[0], item["content"] + item["path"])
        self.assertFalse((self.root / "index.html").exists())
        self.assertFalse((self.root / "style.css").exists())
        self.assertFalse((self.root / "script.js").exists())

    def test_proposal_text_does_not_claim_a_file_was_written(self):
        self._enable()
        proposed = self.session.propose(self._files("src/hello.py", "def hello():\n    return 1\n"))
        self.assertIn("Do not say a file was created or modified", proposed)
        self.assertNotIn("written and verified", proposed)
        self.assertFalse((self.root / "src" / "hello.py").exists())
        written = self._approve()
        self.assertIn("written and verified", written)
        self.assertTrue((self.root / "src" / "hello.py").is_file())


if __name__ == "__main__":
    unittest.main()
