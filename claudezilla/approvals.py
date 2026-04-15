"""Approval gate — agents request human sign-off before sensitive actions."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional


@dataclass
class ApprovalRequest:
    id: str
    ticket_id: str
    action: str              # short label, e.g. "iam-policy-update"
    description: str         # human-readable explanation of the action
    created_at: str          # ISO-8601 UTC
    status: Literal["pending", "approved", "denied"]


def _approvals_dir(root: Path) -> Path:
    d = root / ".claudezilla" / "approvals"
    d.mkdir(parents=True, exist_ok=True)
    return d


class ApprovalsStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._dir = _approvals_dir(root)

    def _path(self, approval_id: str) -> Path:
        return self._dir / f"{approval_id}.json"

    def request(self, ticket_id: str, action: str, description: str) -> ApprovalRequest:
        """Create and persist a new pending approval request."""
        req = ApprovalRequest(
            id=str(uuid.uuid4())[:8],
            ticket_id=ticket_id,
            action=action,
            description=description,
            created_at=datetime.now(timezone.utc).isoformat(),
            status="pending",
        )
        self._path(req.id).write_text(
            json.dumps(asdict(req), indent=2), encoding="utf-8"
        )
        return req

    def respond(self, approval_id: str, approved: bool) -> ApprovalRequest:
        """Record a human response (approve or deny)."""
        path = self._path(approval_id)
        if not path.exists():
            raise FileNotFoundError(f"No approval request {approval_id!r}")
        data = json.loads(path.read_text(encoding="utf-8"))
        data["status"] = "approved" if approved else "denied"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return ApprovalRequest(**data)

    def get_response(self, approval_id: str) -> Optional[bool]:
        """
        Returns True if approved, False if denied, None if still pending.
        Agents poll this to know whether to proceed.
        """
        path = self._path(approval_id)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["status"] == "approved":
            return True
        if data["status"] == "denied":
            return False
        return None

    def list_pending(self) -> list[ApprovalRequest]:
        reqs: list[ApprovalRequest] = []
        for path in sorted(self._dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                req = ApprovalRequest(**data)
                if req.status == "pending":
                    reqs.append(req)
            except Exception:
                continue
        return reqs

    def list_all(self) -> list[ApprovalRequest]:
        reqs: list[ApprovalRequest] = []
        for path in sorted(self._dir.glob("*.json")):
            try:
                reqs.append(ApprovalRequest(**json.loads(path.read_text(encoding="utf-8"))))
            except Exception:
                continue
        return reqs
