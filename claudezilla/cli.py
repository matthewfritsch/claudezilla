"""claudezilla CLI — ticket-driven multi-agent workflow orchestration."""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.markdown import Markdown
from rich.panel import Panel

from claudezilla.ticket import Ticket, TicketStatus, STATUS_COLORS, new_ticket_body
from claudezilla.store import TicketStore

app = typer.Typer(
    name="cz",
    help="claudezilla — ticket-driven multi-agent workflow orchestration",
    no_args_is_help=True,
)

console = Console()


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _store() -> TicketStore:
    """Resolve ticket store from cwd, walking up to find a git root."""
    cwd = Path.cwd()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / ".git").exists():
            return TicketStore(candidate)
    return TicketStore(cwd)


def _status_label(status: TicketStatus) -> str:
    color = STATUS_COLORS[status]
    return f"[{color}]{status.value}[/{color}]"


def _require_ticket(store: TicketStore, ticket_id: str) -> tuple[Ticket, str]:
    try:
        return store.load(ticket_id)
    except FileNotFoundError:
        console.print(f"[red]Ticket {ticket_id!r} not found.[/red]")
        raise typer.Exit(1)


def _resolve_backend(backend_name: Optional[str], store: TicketStore):
    """Return the configured (or overridden) AgentBackend."""
    from claudezilla.config import load_config, backend_from_config
    config = load_config(store.root)
    try:
        return backend_from_config(config, override=backend_name)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)


# ------------------------------------------------------------------ #
# investigate                                                          #
# ------------------------------------------------------------------ #

@app.command()
def investigate(
    problem: str = typer.Argument(..., help="Description of the problem to investigate"),
    backend: Optional[str] = typer.Option(None, "--backend", "-b", help="Backend to use (overrides config)"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the ticket when created"),
):
    """Spawn an investigation agent to write a ticket for PROBLEM."""
    from claudezilla.context import load_relevant_context, format_context_block
    from claudezilla.agent import run_investigation

    store = _store()
    agent_backend = _resolve_backend(backend, store)
    ticket_id = store.next_id()

    ticket = Ticket(
        id=ticket_id,
        title=problem[:80],
        status=TicketStatus.DRAFT,
        created=datetime.now(timezone.utc),
    )
    body = new_ticket_body(problem)
    ticket_path = store.save(ticket, body, git_commit=git_commit)

    console.print(
        f"[dim]Created draft ticket:[/dim] [bold]{ticket_id}[/bold] → {ticket_path}\n"
        f"[dim]Backend:[/dim] {agent_backend.name}"
    )

    context_tickets = load_relevant_context(store, problem)
    context_block = format_context_block(context_tickets)
    if context_tickets:
        console.print(f"[dim]Loaded {len(context_tickets)} relevant past ticket(s) as context.[/dim]")

    console.print("[cyan]Launching investigation agent…[/cyan]")
    exit_code = run_investigation(problem, ticket, ticket_path, context_block, store.root, agent_backend)

    if exit_code == 0:
        console.print(f"[green]Investigation complete.[/green] Review with: [bold]cz show {ticket_id}[/bold]")
    else:
        console.print(f"[red]Agent exited with code {exit_code}.[/red] Ticket draft saved at {ticket_path}")
        raise typer.Exit(exit_code)


# ------------------------------------------------------------------ #
# list / tickets                                                       #
# ------------------------------------------------------------------ #

@app.command(name="list")
@app.command(name="tickets")
def list_tickets(
    status: Optional[str] = typer.Option(None, "--status", "-s", help="Filter by status"),
):
    """List all tickets."""
    store = _store()

    filter_status: Optional[TicketStatus] = None
    if status:
        try:
            filter_status = TicketStatus(status)
        except ValueError:
            valid = [s.value for s in TicketStatus]
            console.print(f"[red]Unknown status {status!r}. Valid: {valid}[/red]")
            raise typer.Exit(1)

    tickets = store.list(status=filter_status)

    if not tickets:
        msg = "No tickets found"
        if filter_status:
            msg += f" with status {filter_status.value!r}"
        console.print(f"[dim]{msg}.[/dim]")
        return

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("ID", style="bold", min_width=7)
    table.add_column("Status", min_width=18)
    table.add_column("Title")
    table.add_column("Created", style="dim", min_width=10)

    for ticket, _ in tickets:
        table.add_row(
            ticket.id,
            _status_label(ticket.status),
            ticket.title,
            ticket.created.strftime("%Y-%m-%d"),
        )

    console.print(table)


# ------------------------------------------------------------------ #
# show                                                                 #
# ------------------------------------------------------------------ #

@app.command()
def show(
    ticket_id: str = typer.Argument(..., help="Ticket ID (e.g. CZ-001)"),
):
    """Display a ticket."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())

    header = (
        f"[bold]{ticket.id}[/bold]  {_status_label(ticket.status)}\n"
        f"[dim]{ticket.title}[/dim]\n"
        f"Created: {ticket.created.strftime('%Y-%m-%d %H:%M UTC')}"
    )
    if ticket.approved_at:
        header += f"  •  Approved: {ticket.approved_at.strftime('%Y-%m-%d %H:%M UTC')}"
    if ticket.tags:
        header += f"\nTags: {', '.join(ticket.tags)}"

    console.print(Panel(header, expand=False))
    console.print(Markdown(body))


# ------------------------------------------------------------------ #
# approve                                                              #
# ------------------------------------------------------------------ #

@app.command()
def approve(
    ticket_id: str = typer.Argument(..., help="Ticket ID to approve"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the status change"),
):
    """Approve a pending_approval ticket."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())

    try:
        ticket.transition_to(TicketStatus.APPROVED)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    store.update(ticket, body, git_commit=git_commit)
    console.print(
        f"[green]Approved[/green] {ticket.id}. "
        f"Execute with: [bold]cz execute {ticket.id}[/bold]"
    )


# ------------------------------------------------------------------ #
# execute                                                              #
# ------------------------------------------------------------------ #

@app.command()
def execute(
    ticket_id: str = typer.Argument(..., help="Ticket ID to execute"),
    backend: Optional[str] = typer.Option(None, "--backend", "-b", help="Backend to use (overrides config)"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit history entries"),
    worktree: bool = typer.Option(False, "--worktree", "-w", help="Execute in a git worktree"),
):
    """Kick off an execution loop for an approved ticket."""
    from claudezilla.agent import run_execution

    store = _store()
    agent_backend = _resolve_backend(backend, store)
    ticket, body = _require_ticket(store, ticket_id.upper())

    try:
        ticket.transition_to(TicketStatus.IN_PROGRESS)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    if worktree:
        branch = f"cz/{ticket.id.lower()}"
        ticket.branch = branch
        ticket.worktree = str(store.root / ".claudezilla" / "worktrees" / ticket.id)
        _setup_worktree(store.root, ticket.worktree, branch)

    ticket_path = store.update(ticket, body, git_commit=git_commit)

    console.print(
        f"[cyan]Executing[/cyan] {ticket.id}  [dim](backend: {agent_backend.name})[/dim]"
    )
    if worktree:
        console.print(f"[dim]Worktree: {ticket.worktree}  Branch: {ticket.branch}[/dim]")

    exit_code = run_execution(ticket, body, ticket_path, store.root, agent_backend)

    if exit_code != 0:
        console.print(f"[red]Agent exited with code {exit_code}.[/red]")
        raise typer.Exit(exit_code)


def _setup_worktree(root: Path, worktree_path: str, branch: str) -> None:
    Path(worktree_path).parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["git", "worktree", "add", "-b", branch, worktree_path],
        cwd=str(root),
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        console.print(f"[red]Failed to create worktree:[/red] {result.stderr.strip()}")
        raise typer.Exit(1)


# ------------------------------------------------------------------ #
# pivot                                                                #
# ------------------------------------------------------------------ #

@app.command()
def pivot(
    ticket_id: str = typer.Argument(..., help="Ticket ID"),
    reason: str = typer.Argument(..., help="Why the current approach needs to change"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the pivot entry"),
):
    """Signal that the current approach needs re-approval. Halts execution."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())

    try:
        ticket.transition_to(TicketStatus.NEEDS_REAPPROVAL)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    store.update(ticket, body, git_commit=False)
    store.append_history(
        ticket.id,
        f"**PIVOT REQUESTED**\n\n{reason}\n\nWaiting for re-approval.",
        git_commit=git_commit,
    )

    console.print(
        f"[yellow]Pivot recorded[/yellow] on {ticket.id}.\n"
        f"Review and re-approve with: [bold]cz approve {ticket.id}[/bold]"
    )


# ------------------------------------------------------------------ #
# close                                                                #
# ------------------------------------------------------------------ #

@app.command()
def close(
    ticket_id: str = typer.Argument(..., help="Ticket ID to close"),
    summary: Optional[str] = typer.Option(None, "--summary", "-s", help="Closing summary"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the closure"),
):
    """Close a complete ticket with an optional summary."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())

    try:
        ticket.transition_to(TicketStatus.CLOSED)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    store.update(ticket, body, git_commit=False)

    closing_note = summary or "Ticket closed."
    store.append_history(
        ticket.id,
        f"**CLOSED**\n\n{closing_note}",
        git_commit=git_commit,
    )

    console.print(f"[dim]Closed[/dim] {ticket.id}.")


# ------------------------------------------------------------------ #
# comment                                                              #
# ------------------------------------------------------------------ #

@app.command()
def comment(
    ticket_id: str = typer.Argument(..., help="Ticket ID"),
    text: str = typer.Argument(..., help="Comment text"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the comment"),
):
    """Append a comment to a ticket's history."""
    store = _store()
    _require_ticket(store, ticket_id.upper())
    store.append_history(ticket_id.upper(), text, git_commit=git_commit)
    console.print(f"[dim]Comment added to[/dim] {ticket_id.upper()}.")


# ------------------------------------------------------------------ #
# complete (agent shortcut)                                            #
# ------------------------------------------------------------------ #

@app.command()
def complete(
    ticket_id: str = typer.Argument(..., help="Ticket ID to mark complete"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the status change"),
):
    """Mark a ticket as complete (agent shortcut before human closes it)."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())

    try:
        ticket.transition_to(TicketStatus.COMPLETE)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)

    store.update(ticket, body, git_commit=git_commit)
    console.print(
        f"[bright_green]Complete[/bright_green] {ticket.id}. "
        f"Review and close with: [bold]cz close {ticket.id}[/bold]"
    )


# ------------------------------------------------------------------ #
# backends                                                             #
# ------------------------------------------------------------------ #

@app.command()
def backends():
    """List all supported backends with availability status."""
    from claudezilla.backends import REGISTRY
    from claudezilla.config import load_config

    store = _store()
    config = load_config(store.root)
    default_name = config.backend

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("Name", min_width=12)
    table.add_column("Available", min_width=10)
    table.add_column("Agentic", min_width=8)
    table.add_column("Notes")

    notes_map: dict[str, str] = {
        "ollama": f"host={config.ollama.host}  model={config.ollama.model}",
        "custom": config.custom.command or "[dim](no command configured)[/dim]",
        "claude-code": "Install: https://claude.ai/code",
        "opencode": "Install: https://opencode.ai",
    }

    for name in sorted(REGISTRY):
        cls = REGISTRY[name]
        try:
            if name == "custom":
                instance = cls(command_template=config.custom.command or "echo {prompt}")
            elif name == "ollama":
                instance = cls(host=config.ollama.host, model=config.ollama.model)
            else:
                instance = cls()

            avail = instance.available()
            agentic = instance.is_agentic
        except Exception:
            avail, agentic = False, True

        avail_str = "[green]✓[/green]" if avail else "[red]✗[/red]"
        agentic_str = "[cyan]yes[/cyan]" if agentic else "[dim]no[/dim]"

        label = f"[bold]{name}[/bold]" if name == default_name else name
        if name == default_name:
            label += " [dim](default)[/dim]"

        table.add_row(label, avail_str, agentic_str, notes_map.get(name, ""))

    console.print(table)


if __name__ == "__main__":
    app()
