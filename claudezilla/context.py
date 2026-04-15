"""Load relevant closed tickets as context for new investigations."""

from __future__ import annotations

from pathlib import Path

import frontmatter

from claudezilla.ticket import Ticket, TicketStatus
from claudezilla.store import TicketStore


def _keyword_score(text: str, query: str) -> int:
    """Simple overlap score: count shared words (length >= 4)."""
    query_words = {w.lower() for w in query.split() if len(w) >= 4}
    text_words = {w.lower() for w in text.split() if len(w) >= 4}
    return len(query_words & text_words)


def load_relevant_context(
    store: TicketStore,
    query: str,
    limit: int = 5,
) -> list[tuple[Ticket, str]]:
    """
    Return up to `limit` closed/complete tickets most relevant to `query`.
    Each item is (ticket_meta, body_excerpt).
    """
    candidates: list[tuple[int, Ticket, str]] = []

    for ticket, path in store.list():
        if ticket.status not in (TicketStatus.CLOSED, TicketStatus.COMPLETE):
            continue
        try:
            post = frontmatter.loads(path.read_text(encoding="utf-8"))
            body = post.content
        except Exception:
            body = ""

        searchable = f"{ticket.title} {ticket.tags} {body}"
        score = _keyword_score(searchable, query)
        if score > 0:
            candidates.append((score, ticket, body))

    candidates.sort(key=lambda t: t[0], reverse=True)
    return [(t, body) for _, t, body in candidates[:limit]]


def format_context_block(tickets: list[tuple[Ticket, str]]) -> str:
    """Format relevant past tickets as a context block for agent prompts."""
    if not tickets:
        return ""

    lines = ["## Relevant Past Tickets\n"]
    for ticket, body in tickets:
        excerpt = body[:500].strip()
        lines.append(
            f"### {ticket.id}: {ticket.title} ({ticket.status.value})\n\n"
            f"{excerpt}\n\n---\n"
        )
    return "\n".join(lines)
