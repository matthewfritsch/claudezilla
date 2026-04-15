"""Ticket model and lifecycle state machine."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, field_validator


class TicketStatus(str, Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    IN_PROGRESS = "in_progress"
    NEEDS_REAPPROVAL = "needs_reapproval"
    COMPLETE = "complete"
    CLOSED = "closed"
    WONT_COMPLETE = "wont_complete"


# Valid state transitions: from → allowed nexts
TRANSITIONS: dict[TicketStatus, set[TicketStatus]] = {
    TicketStatus.DRAFT: {TicketStatus.PENDING_APPROVAL},
    TicketStatus.PENDING_APPROVAL: {TicketStatus.APPROVED, TicketStatus.DRAFT, TicketStatus.WONT_COMPLETE},
    TicketStatus.APPROVED: {TicketStatus.IN_PROGRESS, TicketStatus.PENDING_APPROVAL, TicketStatus.WONT_COMPLETE},
    TicketStatus.IN_PROGRESS: {TicketStatus.NEEDS_REAPPROVAL, TicketStatus.COMPLETE, TicketStatus.WONT_COMPLETE},
    TicketStatus.NEEDS_REAPPROVAL: {TicketStatus.APPROVED, TicketStatus.PENDING_APPROVAL, TicketStatus.WONT_COMPLETE},
    TicketStatus.COMPLETE: {TicketStatus.CLOSED, TicketStatus.IN_PROGRESS},
    TicketStatus.CLOSED: set(),
    TicketStatus.WONT_COMPLETE: {TicketStatus.CLOSED},
}

STATUS_COLORS: dict[TicketStatus, str] = {
    TicketStatus.DRAFT: "dim",
    TicketStatus.PENDING_APPROVAL: "yellow",
    TicketStatus.APPROVED: "green",
    TicketStatus.IN_PROGRESS: "cyan",
    TicketStatus.NEEDS_REAPPROVAL: "red",
    TicketStatus.COMPLETE: "bright_green",
    TicketStatus.CLOSED: "dim",
    TicketStatus.WONT_COMPLETE: "magenta",
}

STATUS_UI_COLORS: dict[str, str] = {
    "draft": "grey",
    "pending_approval": "amber",
    "approved": "green",
    "in_progress": "cyan",
    "needs_reapproval": "red",
    "complete": "light-green",
    "closed": "grey",
    "wont_complete": "red",
}


class Ticket(BaseModel):
    id: str
    title: str
    status: TicketStatus
    created: datetime
    approved_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    tags: list[str] = []
    worktree: Optional[str] = None
    branch: Optional[str] = None

    @field_validator("created", "approved_at", "completed_at", "closed_at", mode="before")
    @classmethod
    def parse_datetime(cls, v: object) -> Optional[datetime]:
        if v is None:
            return None
        if isinstance(v, datetime):
            return v
        if isinstance(v, str):
            return datetime.fromisoformat(v)
        raise ValueError(f"Cannot parse datetime from {v!r}")

    def can_transition_to(self, next_status: TicketStatus) -> bool:
        return next_status in TRANSITIONS.get(self.status, set())

    def transition_to(self, next_status: TicketStatus) -> None:
        if not self.can_transition_to(next_status):
            allowed = {s.value for s in TRANSITIONS.get(self.status, set())}
            raise ValueError(
                f"Cannot transition {self.id} from {self.status.value!r} "
                f"to {next_status.value!r}. Allowed: {allowed or 'none'}"
            )
        self.status = next_status
        now = datetime.now(timezone.utc)
        if next_status == TicketStatus.APPROVED:
            self.approved_at = now
        elif next_status == TicketStatus.COMPLETE:
            self.completed_at = now
        elif next_status == TicketStatus.CLOSED:
            self.closed_at = now

    def to_frontmatter(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status.value,
            "created": self.created.isoformat(),
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None,
            "tags": self.tags,
            "worktree": self.worktree,
            "branch": self.branch,
        }

    @classmethod
    def from_frontmatter(cls, data: dict) -> "Ticket":
        return cls(**data)


def slugify(text: str, max_len: int = 40) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    slug = text[:max_len].rstrip("-")
    # If we truncated mid-word, back up to the last word boundary.
    if len(text) > max_len and "-" in slug:
        slug = slug.rsplit("-", 1)[0]
    return slug


TICKET_BODY_TEMPLATE = """\
# Problem Statement

{problem}

# Proposed Solution

<!-- Describe the chosen approach -->

## Rationale

<!-- Explain why this approach was chosen over alternatives -->

## Alternatives Considered

| Alternative | Why Rejected |
|-------------|--------------|
| <!--     --> | <!--      --> |

# Implementation Plan

<!-- Step-by-step plan -->

# Completion Criteria

- [ ] <!-- Define measurable completion criteria -->

# History

<!-- Agent-managed: append dated entries below -->
"""


def new_ticket_body(problem: str) -> str:
    return TICKET_BODY_TEMPLATE.format(problem=problem)
