"""Claude Code CLI backend."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from claudezilla.backends import AgentBackend, RunRequest, REGISTRY


class ClaudeCodeBackend(AgentBackend):
    """Invokes the `claude` CLI (Claude Code) with --print for non-interactive use."""

    @property
    def name(self) -> str:
        return "claude-code"

    def available(self) -> bool:
        return shutil.which("claude") is not None

    def run(self, request: RunRequest) -> int:
        cmd = ["claude", "--print", request.prompt]
        try:
            result = subprocess.run(cmd, cwd=str(request.cwd))
            return result.returncode
        except FileNotFoundError:
            print(
                "[claudezilla] ERROR: `claude` CLI not found.\n"
                "Install Claude Code from https://claude.ai/code",
                file=sys.stderr,
            )
            return 1


REGISTRY["claude-code"] = ClaudeCodeBackend
