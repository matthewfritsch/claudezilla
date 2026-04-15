"""Ticket store — filesystem-backed, markdown + YAML frontmatter."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import frontmatter

from claudezilla.ticket import Ticket, TicketStatus, slugify


class TicketStore:
    def __init__(self, root: Path):
        self.root = root
        self.tickets_dir = root / ".claudezilla" / "tickets"
        self.tickets_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ #
    # ID generation                                                        #
    # ------------------------------------------------------------------ #

    def next_id(self) -> str:
        existing = list(self.tickets_dir.glob("CZ-*.md"))
        if not existing:
            return "CZ-001"
        nums: list[int] = []
        for f in existing:
            m = re.match(r"CZ-(\d+)", f.stem)
            if m:
                nums.append(int(m.group(1)))
        return f"CZ-{max(nums) + 1:03d}"

    # ------------------------------------------------------------------ #
    # Persistence                                                          #
    # ------------------------------------------------------------------ #

    def _ticket_path(self, ticket: Ticket) -> Path:
        slug = slugify(ticket.title)
        return self.tickets_dir / f"{ticket.id}-{slug}.md"

    def _find_path(self, ticket_id: str) -> Path:
        matches = list(self.tickets_dir.glob(f"{ticket_id}-*.md"))
        if not matches:
            raise FileNotFoundError(f"No ticket found with id {ticket_id!r}")
        if len(matches) > 1:
            raise RuntimeError(f"Multiple files found for {ticket_id}: {matches}")
        return matches[0]

    def save(self, ticket: Ticket, body: str, *, git_commit: bool = False) -> Path:
        path = self._ticket_path(ticket)
        post = frontmatter.Post(body, **ticket.to_frontmatter())
        path.write_text(frontmatter.dumps(post), encoding="utf-8")
        if git_commit:
            self._git_commit(path, f"ticket({ticket.id}): {ticket.status.value}")
        return path

    def load(self, ticket_id: str) -> tuple[Ticket, str]:
        path = self._find_path(ticket_id)
        post = frontmatter.loads(path.read_text(encoding="utf-8"))
        ticket = Ticket.from_frontmatter(dict(post.metadata))
        return ticket, post.content

    def update(self, ticket: Ticket, body: str, *, git_commit: bool = False) -> Path:
        """Rename file if title changed, then save."""
        try:
            old_path = self._find_path(ticket.id)
        except FileNotFoundError:
            old_path = None

        new_path = self._ticket_path(ticket)

        if old_path and old_path != new_path:
            old_path.rename(new_path)

        return self.save(ticket, body, git_commit=git_commit)

    def append_history(
        self,
        ticket_id: str,
        entry: str,
        *,
        git_commit: bool = False,
    ) -> None:
        ticket, body = self.load(ticket_id)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        history_entry = f"\n## {now}\n\n{entry}\n"
        if "# History" in body:
            body = body + history_entry
        else:
            body = body + "\n# History\n" + history_entry
        self.update(ticket, body, git_commit=git_commit)

    # ------------------------------------------------------------------ #
    # Querying                                                             #
    # ------------------------------------------------------------------ #

    def list(self, status: Optional[TicketStatus] = None) -> list[tuple[Ticket, Path]]:
        results: list[tuple[Ticket, Path]] = []
        for path in sorted(self.tickets_dir.glob("CZ-*.md")):
            try:
                post = frontmatter.loads(path.read_text(encoding="utf-8"))
                ticket = Ticket.from_frontmatter(dict(post.metadata))
                if status is None or ticket.status == status:
                    results.append((ticket, path))
            except Exception:
                continue
        return results

    def exists(self, ticket_id: str) -> bool:
        return bool(list(self.tickets_dir.glob(f"{ticket_id}-*.md")))

    # ------------------------------------------------------------------ #
    # Git integration (optional)                                           #
    # ------------------------------------------------------------------ #

    def _git_commit(self, path: Path, message: str) -> None:
        try:
            import git  # type: ignore

            repo = git.Repo(self.root, search_parent_directories=True)
            repo.index.add([str(path.relative_to(self.root))])
            repo.index.commit(message)
        except Exception as exc:
            # Non-fatal — warn but don't crash
            import warnings

            warnings.warn(f"git commit failed: {exc}", stacklevel=2)
