"""Agent backend abstraction — pluggable LLM/agent invocation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class RunRequest:
    """Encapsulates everything a backend needs to run a prompt."""

    prompt: str
    cwd: Path
    # For non-agentic backends (e.g. Ollama): write generated text here.
    output_path: Optional[Path] = None
    # Optional model override (backend may ignore if not applicable).
    model: Optional[str] = None


class AgentBackend(ABC):
    """Abstract base for all agent/LLM backends."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Canonical backend identifier (matches REGISTRY key)."""

    @abstractmethod
    def available(self) -> bool:
        """Return True if this backend is usable in the current environment."""

    @abstractmethod
    def run(self, request: RunRequest) -> int:
        """
        Execute the prompt described by *request*.

        Agentic backends spawn a subprocess and let the agent do all
        file I/O itself.  Non-agentic backends call an HTTP API and
        optionally write the response to request.output_path.

        Returns a UNIX exit code (0 = success).
        """

    def run_capture(self, request: RunRequest) -> tuple[int, str]:
        """
        Execute the prompt and return (exit_code, response_text).
        Backends should override this to capture output rather than stream it.
        Default: delegates to run() and returns empty string.
        """
        return self.run(request), ""

    @property
    def is_agentic(self) -> bool:
        """
        True if this backend can use tools (read/write files, run commands).
        False for raw LLM APIs like Ollama that produce text only.
        """
        return True

    def quota_available(self) -> Optional[bool]:
        """
        Probe whether this backend has quota for new work.
        Returns True (available), False (exhausted), or None (unknown).
        Default: None.
        """
        return None


# ------------------------------------------------------------------ #
# Registry                                                             #
# ------------------------------------------------------------------ #

REGISTRY: dict[str, type[AgentBackend]] = {}

# Known log substrings that indicate daily quota exhaustion per backend.
# Patterns are matched case-insensitively against the last 4 KB of the agent log.
QUOTA_PATTERNS: dict[str, list[str]] = {
    "claude-code": [
        "usage limit reached",
        "claude ai usage limit",
        "you've reached your claude",
        "daily usage limit",
        "rate limit exceeded",
    ],
    "opencode": [
        "usage limit",
        "rate limit",
        "quota exceeded",
    ],
    "ollama":  [],   # no quota
    "custom":  [],   # unknown; user must check
}


def get_backend(name: str, **kwargs: object) -> AgentBackend:
    """
    Instantiate a backend by name.

    Extra kwargs are forwarded to the backend constructor, so you can
    pass e.g. host='http://localhost:11434' for the Ollama backend.

    Raises ValueError with available names when name is unknown.
    """
    cls = REGISTRY.get(name)
    if cls is None:
        available = sorted(REGISTRY)
        raise ValueError(
            f"Unknown backend {name!r}. Available: {available}"
        )
    return cls(**kwargs)


# ------------------------------------------------------------------ #
# Import side-effects: register all built-in backends                  #
# ------------------------------------------------------------------ #

def _load_builtins() -> None:
    from claudezilla.backends import claude_code, opencode, ollama, custom  # noqa: F401


_load_builtins()
