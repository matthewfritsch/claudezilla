"""Agent invocation — builds prompts and dispatches to the configured backend."""

from __future__ import annotations

import sys
from pathlib import Path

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
You are executing a claudezilla ticket as part of a ralph loop.

## Ticket: {ticket.id} — {ticket.title}

{body}

## Instructions

1. Follow the Implementation Plan exactly.
2. After each step, append a History entry to the ticket at:
   {ticket_path}
3. Check each Completion Criterion as you finish it (change `- [ ]` to `- [x]`).
4. If you determine the current approach cannot solve the problem:
   - Run: cz pivot {ticket.id} "<concise reason>"
   - Stop immediately. Do not proceed until re-approved.
5. When ALL completion criteria are checked, run: cz complete {ticket.id}

Never mark criteria complete unless verified. Never skip the pivot check.
"""


# ------------------------------------------------------------------ #
# Invocation                                                           #
# ------------------------------------------------------------------ #

def run_investigation(
    problem: str,
    ticket: Ticket,
    ticket_path: Path,
    context_block: str,
    cwd: Path,
    backend: AgentBackend,
) -> int:
    prompt = build_investigate_prompt(problem, ticket_path, context_block)
    request = RunRequest(
        prompt=prompt,
        cwd=cwd,
        # Non-agentic backends (e.g. Ollama) can't write files themselves;
        # pass output_path so the backend writes the response directly.
        output_path=ticket_path if not backend.is_agentic else None,
    )
    return backend.run(request)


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
