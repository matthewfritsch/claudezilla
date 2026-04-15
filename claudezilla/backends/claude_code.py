"""Claude Code CLI backend."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from claudezilla.backends import AgentBackend, RunRequest, REGISTRY

_PERMISSIONS_FLAGS: dict[str, list[str]] = {
    "unrestricted": ["--dangerously-skip-permissions"],
    "standard":     ["--allowedTools", "Read,Write,Bash"],
    "restricted":   ["--allowedTools", "Read"],
}


class ClaudeCodeBackend(AgentBackend):
    """Invokes the `claude` CLI (Claude Code) in non-interactive mode."""

    def __init__(self, permissions_mode: str = "unrestricted") -> None:
        self.permissions_mode = permissions_mode

    @property
    def name(self) -> str:
        return "claude-code"

    def available(self) -> bool:
        return shutil.which("claude") is not None

    def _build_cmd(self, request: RunRequest) -> list[str]:
        flags = _PERMISSIONS_FLAGS.get(self.permissions_mode, ["--dangerously-skip-permissions"])
        return ["claude", *flags, "--print", request.prompt]

    def run(self, request: RunRequest) -> int:
        cmd = self._build_cmd(request)
        try:
            return subprocess.run(cmd, cwd=str(request.cwd)).returncode
        except FileNotFoundError:
            print(
                "[claudezilla] ERROR: `claude` CLI not found.\n"
                "Install Claude Code from https://claude.ai/code",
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

    def _build_bg_cmd(self, request: RunRequest) -> list[str]:
        flags = _PERMISSIONS_FLAGS.get(self.permissions_mode, ["--dangerously-skip-permissions"])
        return ["claude", *flags, "--print", "--verbose", "--output-format", "stream-json", request.prompt]

    def run_background(self, request: RunRequest, log_path: Path) -> int:
        """Spawn the agent as a detached background process. Returns PID."""
        cmd = self._build_bg_cmd(request)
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
                "[claudezilla] ERROR: `claude` CLI not found.\n"
                "Install Claude Code from https://claude.ai/code",
                file=sys.stderr,
            )
            return -1


    def quota_available(self) -> Optional[bool]:
        if not self.available():
            return None
        try:
            result = subprocess.run(
                ["claude", "--print", "ping"],
                capture_output=True, text=True, timeout=15,
            )
            combined = (result.stdout + result.stderr).lower()
            from claudezilla.backends import QUOTA_PATTERNS
            if any(p in combined for p in QUOTA_PATTERNS.get("claude-code", [])):
                return False
            return True
        except Exception:
            return None


REGISTRY["claude-code"] = ClaudeCodeBackend
