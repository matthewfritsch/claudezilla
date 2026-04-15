"""Registry of background agent processes."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional


@dataclass
class AgentRecord:
    id: str
    ticket_id: str
    type: Literal["investigate", "execute"]
    pid: int
    started_at: str          # ISO-8601 UTC
    log_path: str            # relative to project root
    backend: str


def _agents_dir(root: Path) -> Path:
    d = root / ".claudezilla" / "agents"
    d.mkdir(parents=True, exist_ok=True)
    return d


def make_agent_id(type_: Literal["investigate", "execute"], ticket_id: str) -> str:
    prefix = "inv" if type_ == "investigate" else "exe"
    ts = int(datetime.now(timezone.utc).timestamp())
    return f"{prefix}-{ticket_id}-{ts}"


class AgentsRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._dir = _agents_dir(root)

    def _record_path(self, agent_id: str) -> Path:
        return self._dir / f"{agent_id}.json"

    def log_path(self, agent_id: str) -> Path:
        return self._dir / f"{agent_id}.log"

    def save(self, record: AgentRecord) -> None:
        self._record_path(record.id).write_text(
            json.dumps(asdict(record), indent=2), encoding="utf-8"
        )

    def load(self, agent_id: str) -> AgentRecord:
        path = self._record_path(agent_id)
        if not path.exists():
            raise FileNotFoundError(f"No agent record for {agent_id!r}")
        return AgentRecord(**json.loads(path.read_text(encoding="utf-8")))

    def list(self) -> list[AgentRecord]:
        records: list[AgentRecord] = []
        for path in sorted(self._dir.glob("*.json")):
            try:
                records.append(AgentRecord(**json.loads(path.read_text(encoding="utf-8"))))
            except Exception:
                continue
        return records

    def status(self, record: AgentRecord) -> str:
        """Return 'running', 'quota_exceeded', or 'complete'."""
        try:
            os.kill(record.pid, 0)
            return "running"
        except ProcessLookupError:
            pass
        except PermissionError:
            return "running"

        # Process has exited — inspect log for quota signals.
        from claudezilla.backends import QUOTA_PATTERNS
        patterns = QUOTA_PATTERNS.get(record.backend, [])
        if patterns:
            log = self.root / record.log_path
            if log.exists():
                tail = log.read_text(encoding="utf-8", errors="replace")[-4096:]
                tail_lower = tail.lower()
                if any(p in tail_lower for p in patterns):
                    return "quota_exceeded"
        return "complete"
