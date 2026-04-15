"""Singleton store resolver for the claudezilla web UI."""

from __future__ import annotations

from pathlib import Path

from claudezilla.config import CZConfig, load_config
from claudezilla.store import TicketStore


def _find_root() -> Path:
    cwd = Path.cwd()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / ".git").exists():
            return candidate
    return cwd


def get_store() -> TicketStore:
    return TicketStore(_find_root())


def get_config() -> CZConfig:
    return load_config(_find_root())
