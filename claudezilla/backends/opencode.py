"""OpenCode CLI backend.

TODO: Verify the exact non-interactive invocation flags for opencode once
      https://opencode.ai publishes stable CLI docs. The current implementation
      uses `opencode run "<prompt>"` based on common CLI conventions — adjust
      OPENCODE_CMD if the actual flags differ.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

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

    def run(self, request: RunRequest) -> int:
        cmd = ["opencode", *OPENCODE_RUN_ARGS, request.prompt]
        try:
            result = subprocess.run(cmd, cwd=str(request.cwd))
            return result.returncode
        except FileNotFoundError:
            print(
                "[claudezilla] ERROR: `opencode` CLI not found.\n"
                "Install OpenCode from https://opencode.ai",
                file=sys.stderr,
            )
            return 1


REGISTRY["opencode"] = OpenCodeBackend
