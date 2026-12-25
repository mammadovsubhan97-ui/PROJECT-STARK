import os
import json
import shutil
import time
from pathlib import Path

from path_guard import PathAccessError, confine, open_nofollow
from tool_policy import is_private_file as is_private_path

class ProjectManager:
    def __init__(self, workspace_root: str):
        self.workspace_root = Path(workspace_root)
        self.projects_dir = self.workspace_root / "projects"
        self.current_project = "temp"
        
        # Ensure projects root exists
        if not self.projects_dir.exists():
            self.projects_dir.mkdir(parents=True)
            
        # Clear temp project on startup if it exists
        temp_path = self.projects_dir / "temp"
        if temp_path.exists():
            print("[ProjectManager] Clearing temp project...")
            shutil.rmtree(temp_path)
            
        # Ensure temp project receives fresh creation
        self.create_project("temp")

    def create_project(self, name: str):
        """Creates a new project directory with subfolders."""
        # Sanitize name to be safe for filesystem
        safe_name = "".join([c for c in name if c.isalnum() or c in (' ', '-', '_')]).strip()
        project_path = self.projects_dir / safe_name
        if project_path.is_symlink():
            return False, f"Project '{safe_name}' is not a real directory."

        if not project_path.exists():
            project_path.mkdir()
            (project_path / "cad").mkdir()
            (project_path / "browser").mkdir()
            print(f"[ProjectManager] Created project: {safe_name}")
            return True, f"Project '{safe_name}' created."
        return False, f"Project '{safe_name}' already exists."

    def switch_project(self, name: str):
        """Switches the active project context."""
        safe_name = "".join([c for c in name if c.isalnum() or c in (' ', '-', '_')]).strip()
        project_path = self.projects_dir / safe_name
        if project_path.is_symlink():
            return False, f"Project '{safe_name}' is not a real directory."

        if project_path.exists() and project_path.is_dir():
            self.current_project = safe_name
            print(f"[ProjectManager] Switched to project: {safe_name}")
            return True, f"Switched to project '{safe_name}'."
        return False, f"Project '{safe_name}' does not exist."

    def list_projects(self):
        """Returns a list of available projects."""
        names = []
        for entry in self.projects_dir.iterdir():
            if entry.is_symlink() or not entry.is_dir():
                continue
            names.append(entry.name)
        return names

    def get_current_project_path(self):
        return confine(self.projects_dir, self.current_project)

    def log_chat(self, sender: str, text: str):
        """Appends a chat message to the current project's history."""
        log_file = confine(self.get_current_project_path(), "chat_history.jsonl")
        stored = text
        notice = None
        try:
            from memory_db import emit_notice, get_store, redact_secrets
            project_name = None if self.current_project == "temp" else self.current_project
            notice = get_store().record_turn(sender, text, project_name)
            stored = (notice or {}).get("stored_text") or redact_secrets(text)[0]
            emit_notice(notice)
        except Exception as exc:
            print(f"[ProjectManager] [ERR] Memory archive failed: {exc}")
            try:
                from memory_db import redact_secrets
                stored = redact_secrets(text)[0]
            except Exception:
                stored = text
        entry = {
            "timestamp": time.time(),
            "sender": sender,
            "text": stored
        }
        fd = open_nofollow(log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        return notice

    def save_cad_artifact(self, source_path: str, prompt: str):
        """Copies a generated CAD file to the project's 'cad' folder."""
        # Create a filename based on timestamp and prompt
        timestamp = int(time.time())
        # Brief sanitization of prompt for filename
        safe_prompt = "".join([c for c in prompt if c.isalnum() or c in (' ', '-', '_')])[:30].strip().replace(" ", "_")
        filename = f"{timestamp}_{safe_prompt}.stl"
        
        try:
            source = confine(self.projects_dir, source_path)
            if not source.is_file():
                print(f"[ProjectManager] [ERR] Source file not found: {source_path}")
                return None
            dest_path = confine(self.get_current_project_path(), str(Path("cad") / filename))
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest_path)
            print(f"[ProjectManager] Saved CAD artifact to: {dest_path}")
            return str(dest_path)
        except Exception as e:
            print(f"[ProjectManager] [ERR] Failed to save artifact: {e}")
            return None

    def get_project_context(self, max_file_size: int = 10000) -> str:
        """
        Gathers context about the current project for the AI.
        Lists all files and reads text file contents (up to max_file_size bytes).
        """
        project_path = self.get_current_project_path()
        if not project_path.exists():
            return f"Project '{self.current_project}' does not exist."

        context_lines = [f"=== Project Context: '{self.current_project}' ==="]
        context_lines.append(f"Project directory: {project_path}")
        context_lines.append("")

        # List all files recursively
        all_files = []
        for root, dirs, files in os.walk(project_path, followlinks=False):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
            for f in files:
                full = os.path.join(root, f)
                if os.path.islink(full) or is_private_path(f):
                    continue
                rel_path = os.path.relpath(full, project_path)
                all_files.append(rel_path)

        if not all_files:
            context_lines.append("(No files in project yet)")
        else:
            context_lines.append(f"Files ({len(all_files)} total):")
            for f in all_files:
                context_lines.append(f"  - {f}")

        context_lines.append("")

        # Read text files (skip binary and large files)
        text_extensions = {'.txt', '.py', '.js', '.jsx', '.ts', '.tsx', '.json', '.md', '.html', '.css', '.jsonl'}
        for rel_path in all_files:
            ext = os.path.splitext(rel_path)[1].lower()
            if ext not in text_extensions or is_private_path(rel_path):
                continue

            try:
                full_path = confine(project_path, rel_path)
                file_size = full_path.stat().st_size
                if file_size > max_file_size:
                    context_lines.append(f"--- {rel_path} (too large: {file_size} bytes, skipped) ---")
                    continue

                with open(full_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                context_lines.append(f"--- {rel_path} ---")
                context_lines.append(content)
                context_lines.append("")
            except Exception as e:
                context_lines.append(f"--- {rel_path} (error reading: {e}) ---")

        return "\n".join(context_lines)

    def get_recent_chat_history(self, limit: int = 10):
        """Returns the last 'limit' chat messages from history."""
        try:
            log_file = confine(self.get_current_project_path(), "chat_history.jsonl")
        except PathAccessError:
            return []
        if log_file.is_symlink() or not log_file.is_file():
            return []

        try:
            fd = open_nofollow(log_file, os.O_RDONLY)
            with os.fdopen(fd, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
            # Parse last N lines
            history = []
            for line in lines[-limit:]:
                try:
                    entry = json.loads(line)
                    history.append(entry)
                except json.JSONDecodeError:
                    continue
            return history
        except Exception as e:
            print(f"[ProjectManager] [ERR] Failed to read chat history: {e}")
            return []

