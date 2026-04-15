"""claudezilla configuration — loaded from .claudezilla/config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from claudezilla.backends import AgentBackend, get_backend


@dataclass
class OllamaConfig:
    host: str = "http://localhost:11434"
    model: str = "llama3.2"


@dataclass
class CustomConfig:
    command: str = ""


@dataclass
class CZConfig:
    backend: str = "claude-code"
    model: Optional[str] = None
    # "unrestricted" → --dangerously-skip-permissions
    # "standard"     → --allowedTools Read,Write,Bash
    # "restricted"   → --allowedTools Read
    permissions: str = "unrestricted"
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    custom: CustomConfig = field(default_factory=CustomConfig)


def load_config(root: Path) -> CZConfig:
    """Load .claudezilla/config.toml from *root*. Returns defaults if absent."""
    config_path = root / ".claudezilla" / "config.toml"
    if not config_path.exists():
        return CZConfig()

    with config_path.open("rb") as f:
        data = tomllib.load(f)

    agent_data = data.get("agent", {})
    ollama_data = agent_data.get("ollama", {})
    custom_data = agent_data.get("custom", {})

    return CZConfig(
        backend=agent_data.get("backend", "claude-code"),
        model=agent_data.get("model"),
        permissions=agent_data.get("permissions", "unrestricted"),
        ollama=OllamaConfig(
            host=ollama_data.get("host", "http://localhost:11434"),
            model=ollama_data.get("model", "llama3.2"),
        ),
        custom=CustomConfig(
            command=custom_data.get("command", ""),
        ),
    )


def backend_from_config(config: CZConfig, override: Optional[str] = None) -> AgentBackend:
    """
    Instantiate the configured (or overridden) backend.
    Passes backend-specific constructor kwargs including permissions_mode.
    """
    name = override or config.backend

    kwargs: dict[str, object] = {}
    if name == "claude-code":
        kwargs["permissions_mode"] = config.permissions
    elif name == "ollama":
        kwargs["host"] = config.ollama.host
        kwargs["model"] = config.ollama.model
    elif name == "custom":
        if not config.custom.command:
            raise ValueError(
                "custom backend requires [agent.custom] command in config.toml"
            )
        kwargs["command_template"] = config.custom.command

    return get_backend(name, **kwargs)
