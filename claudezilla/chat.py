"""Ticket-scoped chat — persistent conversation history with the backend."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


@dataclass
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str
    timestamp: str


class ChatStore:
    def __init__(self, root: Path):
        self.root = root
        self._chat_dir = root / ".claudezilla" / "chats"

    def _path(self, ticket_id: str) -> Path:
        return self._chat_dir / f"{ticket_id}.jsonl"

    def append(self, ticket_id: str, msg: ChatMessage) -> None:
        path = self._path(ticket_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "role": msg.role,
                "content": msg.content,
                "timestamp": msg.timestamp,
            }) + "\n")

    def load(self, ticket_id: str) -> list[ChatMessage]:
        path = self._path(ticket_id)
        if not path.exists():
            return []
        messages: list[ChatMessage] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                messages.append(ChatMessage(
                    role=data["role"],
                    content=data["content"],
                    timestamp=data.get("timestamp", ""),
                ))
            except (json.JSONDecodeError, KeyError):
                continue
        return messages


def build_chat_prompt(ticket_body: str, history: list[ChatMessage], new_message: str) -> str:
    """Construct a single prompt from ticket context + prior turns + new message."""
    lines: list[str] = []
    lines.append("You are a helpful assistant discussing a claudezilla ticket with a human reviewer.")
    lines.append("Answer questions, explain your reasoning, and help the reviewer understand the proposed solution.")
    lines.append("")
    lines.append("## Ticket")
    lines.append("")
    lines.append(ticket_body.strip())
    lines.append("")

    if history:
        lines.append("## Prior Conversation")
        lines.append("")
        for msg in history:
            prefix = "Reviewer" if msg.role == "user" else "Assistant"
            lines.append(f"**{prefix}:** {msg.content}")
            lines.append("")

    lines.append("## New Question")
    lines.append("")
    lines.append(new_message)
    lines.append("")
    lines.append("Respond directly and concisely. Do not repeat the ticket body.")

    return "\n".join(lines)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
