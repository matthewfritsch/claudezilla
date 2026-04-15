"""Ollama HTTP API backend (non-agentic: generates text, no tool use)."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from typing import Optional

from claudezilla.backends import AgentBackend, RunRequest, REGISTRY

DEFAULT_HOST = "http://localhost:11434"
DEFAULT_MODEL = "llama3.2"


class OllamaBackend(AgentBackend):
    """
    Calls the local Ollama server via its HTTP API.

    Because Ollama has no tool-use capability, this backend is non-agentic:
    - For `investigate`: the prompt should include all codebase context inline.
      The response is written to request.output_path (the ticket file).
    - For `execute`: not supported — Ollama cannot edit files or run commands.
    """

    def __init__(
        self,
        host: str = DEFAULT_HOST,
        model: str = DEFAULT_MODEL,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model

    @property
    def name(self) -> str:
        return "ollama"

    @property
    def is_agentic(self) -> bool:
        return False

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.host}/api/tags", timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    def run(self, request: RunRequest) -> int:
        payload = json.dumps(
            {"model": request.model or self.model, "prompt": request.prompt, "stream": True}
        ).encode()

        req = urllib.request.Request(
            f"{self.host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        collected: list[str] = []
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                for raw_line in resp:
                    line = raw_line.decode().strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    token = chunk.get("response", "")
                    sys.stdout.write(token)
                    sys.stdout.flush()
                    collected.append(token)
                    if chunk.get("done"):
                        break
        except urllib.error.URLError as exc:
            print(
                f"\n[claudezilla] ERROR: Ollama request failed: {exc}\n"
                f"Is Ollama running at {self.host}?",
                file=sys.stderr,
            )
            return 1

        full_response = "".join(collected)
        print()  # newline after streaming output

        if request.output_path is not None:
            request.output_path.parent.mkdir(parents=True, exist_ok=True)
            request.output_path.write_text(full_response, encoding="utf-8")

        return 0

    def run_capture(self, request: RunRequest) -> tuple[int, str]:
        payload = json.dumps(
            {"model": request.model or self.model, "prompt": request.prompt, "stream": True}
        ).encode()

        req = urllib.request.Request(
            f"{self.host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        collected: list[str] = []
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                for raw_line in resp:
                    line = raw_line.decode().strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    token = chunk.get("response", "")
                    collected.append(token)
                    if chunk.get("done"):
                        break
        except urllib.error.URLError:
            return 1, ""

        return 0, "".join(collected)

    def quota_available(self) -> Optional[bool]:
        # Ollama has no usage quota.
        return True if self.available() else None


REGISTRY["ollama"] = OllamaBackend
