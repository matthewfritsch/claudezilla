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

    @property
    def is_agentic(self) -> bool:
        """
        True if this backend can use tools (read/write files, run commands).
        False for raw LLM APIs like Ollama that produce text only.
        """
        return True


# ------------------------------------------------------------------ #
# Registry                                                             #
# ------------------------------------------------------------------ #

REGISTRY: dict[str, type[AgentBackend]] = {}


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
