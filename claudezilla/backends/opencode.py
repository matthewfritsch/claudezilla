"""OpenCode CLI backend.

TODO: Verify the exact non-interactive invocation flags for opencode once
      https://opencode.ai publishes stable CLI docs. The current implementation
      uses `opencode run "<prompt>"` based on common CLI conventions — adjust
      OPENCODE_RUN_ARGS if the actual flags differ.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from claudezilla.backends import AgentBackend, RunRequest, REGISTRY

# Adjust this if the opencode CLI uses different flags for non-interactive mode.
OPENCODE_RUN_ARGS = ["run"]


class OpenCodeBackend(AgentBackend):
    """Invokes the `opencode` CLI agent."""

    @property
    def name(self) -> str:
        return "opencode"

    def available(self) -> bool:
        return shutil.which("opencode") is not None

    def _build_cmd(self, request: RunRequest) -> list[str]:
        return ["opencode", *OPENCODE_RUN_ARGS, request.prompt]

    def run(self, request: RunRequest) -> int:
        cmd = self._build_cmd(request)
        try:
            return subprocess.run(cmd, cwd=str(request.cwd)).returncode
        except FileNotFoundError:
            print(
                "[claudezilla] ERROR: `opencode` CLI not found.\n"
                "Install OpenCode from https://opencode.ai",
                file=sys.stderr,
            )
            return 1

    def run_capture(self, request: RunRequest) -> tuple[int, str]:
        cmd = self._build_cmd(request)
        try:
            result = subprocess.run(
                cmd, cwd=str(request.cwd),
                capture_output=True, text=True,
            )
            return result.returncode, result.stdout.strip()
        except FileNotFoundError:
            return 1, ""

    def run_background(self, request: RunRequest, log_path: Path) -> int:
        """Spawn the agent as a detached background process. Returns PID."""
        # TODO: opencode has no --verbose equivalent; all intermediate output
        # (tool calls, reasoning steps) is suppressed in background mode.
        # Once opencode publishes a verbosity flag, apply the _build_bg_cmd
        # pattern from ClaudeCodeBackend here.
        cmd = self._build_cmd(request)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with log_path.open("w") as log:
                proc = subprocess.Popen(
                    cmd,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    cwd=str(request.cwd),
                    start_new_session=True,
                )
            return proc.pid
        except FileNotFoundError:
            print(
                "[claudezilla] ERROR: `opencode` CLI not found.\n"
                "Install OpenCode from https://opencode.ai",
                file=sys.stderr,
            )
            return -1


    def quota_available(self) -> Optional[bool]:
        if not self.available():
            return None
        try:
            result = subprocess.run(
                ["opencode", *OPENCODE_RUN_ARGS, "ping"],
                capture_output=True, text=True, timeout=15,
            )
            combined = (result.stdout + result.stderr).lower()
            from claudezilla.backends import QUOTA_PATTERNS
            if any(p in combined for p in QUOTA_PATTERNS.get("opencode", [])):
                return False
            return True
        except Exception:
            return None


REGISTRY["opencode"] = OpenCodeBackend
