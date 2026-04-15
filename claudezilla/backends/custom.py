"""Custom command backend — user-defined shell command template."""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path

from claudezilla.backends import AgentBackend, RunRequest, REGISTRY


class CustomBackend(AgentBackend):
    """
    Executes an arbitrary command template supplied by the user.

    Template placeholders:
      {prompt}  — the full prompt string (shell-quoted automatically)
      {cwd}     — the working directory path

    Example config.toml:
      [agent.custom]
      command = "my-agent --task {prompt} --dir {cwd}"
    """

    def __init__(self, command_template: str) -> None:
        if not command_template:
            raise ValueError("custom backend requires a non-empty command_template")
        self.command_template = command_template

    @property
    def name(self) -> str:
        return "custom"

    def available(self) -> bool:
        return True

    def _build_cmd_str(self, request: RunRequest) -> str:
        return self.command_template.format(
            prompt=shlex.quote(request.prompt),
            cwd=shlex.quote(str(request.cwd)),
        )

    def run(self, request: RunRequest) -> int:
        cmd_str = self._build_cmd_str(request)
        return subprocess.run(cmd_str, shell=True, cwd=str(request.cwd)).returncode

    def run_capture(self, request: RunRequest) -> tuple[int, str]:
        cmd_str = self._build_cmd_str(request)
        result = subprocess.run(
            cmd_str, shell=True, cwd=str(request.cwd),
            capture_output=True, text=True,
        )
        return result.returncode, result.stdout.strip()

    def run_background(self, request: RunRequest, log_path: Path) -> int:
        """Spawn the command as a detached background process. Returns PID."""
        cmd_str = self._build_cmd_str(request)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w") as log:
            proc = subprocess.Popen(
                cmd_str,
                shell=True,
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=str(request.cwd),
                start_new_session=True,
            )
        return proc.pid


REGISTRY["custom"] = CustomBackend
