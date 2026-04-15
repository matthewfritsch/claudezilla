"""Custom command backend — user-defined shell command template."""

from __future__ import annotations

import shlex
import subprocess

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

    The backend is always considered agentic: it is the user's responsibility
    to ensure the command can perform file I/O and execute tasks.
    """

    def __init__(self, command_template: str) -> None:
        if not command_template:
            raise ValueError("custom backend requires a non-empty command_template")
        self.command_template = command_template

    @property
    def name(self) -> str:
        return "custom"

    def available(self) -> bool:
        return True  # User's responsibility to ensure the command exists.

    def run(self, request: RunRequest) -> int:
        cmd_str = self.command_template.format(
            prompt=shlex.quote(request.prompt),
            cwd=shlex.quote(str(request.cwd)),
        )
        result = subprocess.run(cmd_str, shell=True, cwd=str(request.cwd))
        return result.returncode


REGISTRY["custom"] = CustomBackend
