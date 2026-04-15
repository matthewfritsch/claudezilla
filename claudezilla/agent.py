"""Agent invocation — builds prompts and dispatches to the configured backend."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from claudezilla.backends import AgentBackend, RunRequest
from claudezilla.ticket import Ticket


# ------------------------------------------------------------------ #
# Prompt builders                                                      #
# ------------------------------------------------------------------ #

def build_investigate_prompt(problem: str, ticket_path: Path, context_block: str) -> str:
    return f"""\
You are performing a codebase investigation to write a claudezilla ticket.

## Your Task

Investigate the following problem thoroughly, then write a complete ticket to:
  {ticket_path}

The ticket file already exists with a template — read it, then overwrite it
with your completed version.  Set the `status` field in the frontmatter to
"pending_approval" when done.

## Problem Description

{problem}

{context_block}

## Ticket Sections to Complete

1. **Problem Statement** — precise description of the problem with evidence from the codebase
2. **Proposed Solution** — the specific approach you recommend
3. **Rationale** — why this approach over alternatives
4. **Alternatives Considered** — at least 2 alternatives with reasons rejected
5. **Implementation Plan** — concrete, ordered steps an agent can execute
6. **Completion Criteria** — measurable checklist items

Be thorough. This ticket will be read by a human who will approve or reject it,
and then executed by an autonomous agent. Ambiguity is expensive.
"""


def build_execute_prompt(ticket: Ticket, body: str, ticket_path: Path) -> str:
    return f"""\
You are executing a claudezilla ticket.

## Ticket: {ticket.id} — {ticket.title}

{body}

## Instructions

1. Follow the Implementation Plan exactly.
2. After each step, append a History entry to the ticket at:
   {ticket_path}
3. Check each Completion Criterion as you finish it (change `- [ ]` to `- [x]`).
4. **Sensitive actions** (cloud permissions, destructive writes, external API calls):
   - Write an approval request:
       cz request-approval {ticket.id} <action-label> "<one-line description>"
   - Wait for human approval:
       cz check-approval <approval-id>   # returns "approved", "denied", or "pending"
   - Only proceed once you receive "approved". If "denied", skip or pivot.
5. If the current approach cannot solve the problem:
   - Run: cz pivot {ticket.id} "<concise reason>"
   - Stop immediately. Do not proceed until re-approved.
6. When ALL completion criteria are checked, run: cz complete {ticket.id}
7. If the ticket is fundamentally infeasible (required API absent, wrong assumptions,
   out of scope), run: cz wont-complete {ticket.id} "<concise reason>" and stop.
   Do NOT call pivot for infeasibility — use wont-complete.

Never mark criteria complete unless verified.
"""


# ------------------------------------------------------------------ #
# Synchronous invocation                                               #
# ------------------------------------------------------------------ #

def run_investigation(
    problem: str,
    ticket: Ticket,
    ticket_path: Path,
    context_block: str,
    cwd: Path,
    backend: AgentBackend,
) -> int:
    """Run investigation synchronously. Includes panic fallback if ticket not written."""
    prompt = build_investigate_prompt(problem, ticket_path, context_block)
    request = RunRequest(
        prompt=prompt,
        cwd=cwd,
        output_path=ticket_path if not backend.is_agentic else None,
    )

    mtime_before = ticket_path.stat().st_mtime if ticket_path.exists() else None
    exit_code = backend.run(request)

    if exit_code == 0 and backend.is_agentic:
        mtime_after = ticket_path.stat().st_mtime if ticket_path.exists() else None
        if mtime_before == mtime_after:
            print(
                f"\n[PANIC] Agent exited 0 but did not write to {ticket_path}\n"
                "The agent ran but produced no output to the ticket file.\n"
                "Check agent permissions — try setting permissions='unrestricted' in config.toml\n"
                "or pass --dangerously-skip-permissions to the backend.",
                file=sys.stdout,
            )
            return 2

    if exit_code == 0 and not backend.is_agentic:
        if not ticket_path.exists():
            print(
                f"\n[PANIC] Non-agentic backend returned 0 but {ticket_path} was not created.",
                file=sys.stdout,
            )
            return 2

    return exit_code


def run_execution(
    ticket: Ticket,
    body: str,
    ticket_path: Path,
    cwd: Path,
    backend: AgentBackend,
) -> int:
    if not backend.is_agentic:
        print(
            f"[claudezilla] ERROR: backend {backend.name!r} is non-agentic and cannot "
            "execute tickets (it has no tool-use capability).\n"
            "Use an agentic backend such as claude-code, opencode, or custom.",
            file=sys.stderr,
        )
        return 1

    prompt = build_execute_prompt(ticket, body, ticket_path)
    request = RunRequest(prompt=prompt, cwd=cwd)
    return backend.run(request)


# ------------------------------------------------------------------ #
# Background invocation                                                #
# ------------------------------------------------------------------ #

def run_investigation_background(
    problem: str,
    ticket: Ticket,
    ticket_path: Path,
    context_block: str,
    cwd: Path,
    backend: AgentBackend,
) -> "Optional[AgentRecord]":
    """
    Spawn an investigation agent as a detached background process.
    Returns an AgentRecord on success, None if the backend does not support
    background execution.
    """
    from claudezilla.agents_registry import AgentsRegistry, AgentRecord, make_agent_id

    if not hasattr(backend, "run_background"):
        return None

    prompt = build_investigate_prompt(problem, ticket_path, context_block)
    request = RunRequest(
        prompt=prompt,
        cwd=cwd,
        output_path=ticket_path if not backend.is_agentic else None,
    )

    registry = AgentsRegistry(cwd)
    agent_id = make_agent_id("investigate", ticket.id)
    log_path = registry.log_path(agent_id)

    pid = backend.run_background(request, log_path)
    if pid <= 0:
        return None

    record = AgentRecord(
        id=agent_id,
        ticket_id=ticket.id,
        type="investigate",
        pid=pid,
        started_at=datetime.now(timezone.utc).isoformat(),
        log_path=str(log_path.relative_to(cwd)),
        backend=backend.name,
    )
    registry.save(record)
    return record


def run_execution_background(
    ticket: "Ticket",
    body: str,
    ticket_path: Path,
    cwd: Path,
    backend: AgentBackend,
) -> "Optional[AgentRecord]":
    """
    Spawn an execution agent as a detached background process.
    Returns an AgentRecord on success, None if the backend does not support
    background execution or is non-agentic.
    """
    from claudezilla.agents_registry import AgentsRegistry, AgentRecord, make_agent_id

    if not backend.is_agentic:
        print(
            f"[claudezilla] ERROR: backend {backend.name!r} is non-agentic and cannot "
            "execute tickets (it has no tool-use capability).",
            file=sys.stderr,
        )
        return None

    if not hasattr(backend, "run_background"):
        return None

    prompt = build_execute_prompt(ticket, body, ticket_path)
    request = RunRequest(prompt=prompt, cwd=cwd)

    registry = AgentsRegistry(cwd)
    agent_id = make_agent_id("execute", ticket.id)
    log_path = registry.log_path(agent_id)

    pid = backend.run_background(request, log_path)
    if pid <= 0:
        return None

    record = AgentRecord(
        id=agent_id,
        ticket_id=ticket.id,
        type="execute",
        pid=pid,
        started_at=datetime.now(timezone.utc).isoformat(),
        log_path=str(log_path.relative_to(cwd)),
        backend=backend.name,
    )
    registry.save(record)
    return record
