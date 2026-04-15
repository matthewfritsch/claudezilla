"""claudezilla CLI — ticket-driven multi-agent workflow orchestration."""

from __future__ import annotations

import subprocess
import time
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
    backend: Optional[str] = typer.Option(None, "--backend", "-b", help="Backend override"),
    foreground: bool = typer.Option(False, "--foreground", "-F", help="Block until investigation completes"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit the ticket when created"),
):
    """Create a ticket and launch an investigation agent (background by default)."""
    from claudezilla.context import load_relevant_context, format_context_block
    from claudezilla.title import generate_title
    from claudezilla.agent import run_investigation, run_investigation_background

    store = _store()
    agent_backend = _resolve_backend(backend, store)

    console.print("[dim]Generating title…[/dim]")
    title = generate_title(problem)
    ticket_id = store.next_id()

    ticket = Ticket(
        id=ticket_id,
        title=title,
        status=TicketStatus.DRAFT,
        created=datetime.now(timezone.utc),
    )
    body = new_ticket_body(problem)
    ticket_path = store.save(ticket, body, git_commit=git_commit)

    console.print(
        f"[dim]Ticket:[/dim] [bold]{ticket_id}[/bold] — {title}\n"
        f"[dim]Backend:[/dim] {agent_backend.name}  "
        f"[dim]File:[/dim] {ticket_path}"
    )

    context_tickets = load_relevant_context(store, problem)
    context_block = format_context_block(context_tickets)
    if context_tickets:
        console.print(f"[dim]Context: {len(context_tickets)} related ticket(s) loaded.[/dim]")

    if foreground or not hasattr(agent_backend, "run_background"):
        console.print("[cyan]Investigating (foreground)…[/cyan]")
        exit_code = run_investigation(problem, ticket, ticket_path, context_block, store.root, agent_backend)
        if exit_code == 0:
            console.print(f"[green]Done.[/green] Review: [bold]cz show {ticket_id}[/bold]")
        else:
            console.print(f"[red]Agent exited {exit_code}.[/red]")
            raise typer.Exit(exit_code)
        return

    record = run_investigation_background(problem, ticket, ticket_path, context_block, store.root, agent_backend)
    if record is None:
        console.print("[red]Background spawn failed.[/red]")
        raise typer.Exit(1)

    console.print(
        f"[green]Investigation started[/green] in background.\n"
        f"  Agent ID : [bold]{record.id}[/bold]\n"
        f"  PID      : {record.pid}\n"
        f"  Log      : {record.log_path}\n\n"
        f"  [dim]cz show-agent-output {record.id}[/dim]  — view output\n"
        f"  [dim]cz show-agent-output {record.id} --follow[/dim]  — tail output\n"
        f"  [dim]cz show {ticket_id}[/dim]  — review ticket when done"
    )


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
        console.print(f"[dim]No tickets found{f' with status {filter_status.value!r}' if filter_status else ''}.[/dim]")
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
# approve (ticket)                                                     #
# ------------------------------------------------------------------ #

@app.command()
def approve(
    ticket_id: str = typer.Argument(..., help="Ticket ID to approve"),
    git_commit: bool = typer.Option(False, "--commit"),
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
    console.print(f"[green]Approved[/green] {ticket.id}. Execute: [bold]cz execute {ticket.id}[/bold]")


# ------------------------------------------------------------------ #
# execute                                                              #
# ------------------------------------------------------------------ #

@app.command()
def execute(
    ticket_id: str = typer.Argument(..., help="Ticket ID to execute"),
    backend: Optional[str] = typer.Option(None, "--backend", "-b"),
    git_commit: bool = typer.Option(False, "--commit"),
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
    console.print(f"[cyan]Executing[/cyan] {ticket.id}  [dim](backend: {agent_backend.name})[/dim]")

    exit_code = run_execution(ticket, body, ticket_path, store.root, agent_backend)
    if exit_code != 0:
        console.print(f"[red]Agent exited {exit_code}.[/red]")
        raise typer.Exit(exit_code)


def _setup_worktree(root: Path, worktree_path: str, branch: str) -> None:
    Path(worktree_path).parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["git", "worktree", "add", "-b", branch, worktree_path],
        cwd=str(root), capture_output=True, text=True,
    )
    if result.returncode != 0:
        console.print(f"[red]Failed to create worktree:[/red] {result.stderr.strip()}")
        raise typer.Exit(1)


# ------------------------------------------------------------------ #
# pivot / complete / close / comment                                   #
# ------------------------------------------------------------------ #

@app.command()
def pivot(
    ticket_id: str = typer.Argument(...),
    reason: str = typer.Argument(..., help="Why the approach needs to change"),
    git_commit: bool = typer.Option(False, "--commit"),
):
    """Signal pivot — transitions ticket to needs_reapproval."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())
    try:
        ticket.transition_to(TicketStatus.NEEDS_REAPPROVAL)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    store.update(ticket, body)
    store.append_history(ticket.id, f"**PIVOT REQUESTED**\n\n{reason}\n\nWaiting for re-approval.", git_commit=git_commit)
    console.print(f"[yellow]Pivot recorded[/yellow] on {ticket.id}. Re-approve: [bold]cz approve {ticket.id}[/bold]")


@app.command(name="wont-complete")
def wont_complete(
    ticket_id: str = typer.Argument(...),
    reason: str = typer.Argument(..., help="Why this ticket cannot be completed"),
    git_commit: bool = typer.Option(False, "--commit"),
):
    """Mark a ticket as will-not-complete (infeasible or not worth pursuing)."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())
    try:
        ticket.transition_to(TicketStatus.WONT_COMPLETE)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    store.update(ticket, body)
    store.append_history(
        ticket.id,
        f"**WILL NOT COMPLETE**\n\n{reason}",
        git_commit=git_commit,
    )
    console.print(f"[magenta]Will not complete[/magenta] {ticket.id}.")


@app.command()
def complete(
    ticket_id: str = typer.Argument(...),
    git_commit: bool = typer.Option(False, "--commit"),
):
    """Mark a ticket complete (agent shortcut before human closes it)."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())
    try:
        ticket.transition_to(TicketStatus.COMPLETE)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    store.update(ticket, body, git_commit=git_commit)
    console.print(f"[bright_green]Complete[/bright_green] {ticket.id}. Close: [bold]cz close {ticket.id}[/bold]")


@app.command()
def close(
    ticket_id: str = typer.Argument(...),
    summary: Optional[str] = typer.Option(None, "--summary", "-s"),
    git_commit: bool = typer.Option(False, "--commit"),
):
    """Close a complete ticket with an optional summary."""
    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())
    try:
        ticket.transition_to(TicketStatus.CLOSED)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    store.update(ticket, body)
    store.append_history(ticket.id, f"**CLOSED**\n\n{summary or 'Ticket closed.'}", git_commit=git_commit)
    console.print(f"[dim]Closed[/dim] {ticket.id}.")


@app.command()
def comment(
    ticket_id: str = typer.Argument(...),
    text: str = typer.Argument(...),
    git_commit: bool = typer.Option(False, "--commit"),
):
    """Append a comment to a ticket's history."""
    store = _store()
    _require_ticket(store, ticket_id.upper())
    store.append_history(ticket_id.upper(), text, git_commit=git_commit)
    console.print(f"[dim]Comment added to[/dim] {ticket_id.upper()}.")


# ------------------------------------------------------------------ #
# retitle                                                              #
# ------------------------------------------------------------------ #

@app.command()
def retitle(
    ticket_id: Optional[str] = typer.Argument(None, help="Ticket ID (e.g. CZ-001), or omit with --all"),
    all_: bool = typer.Option(False, "--all", "-a", help="Retitle all tickets"),
    git_commit: bool = typer.Option(False, "--commit", help="Git-commit each rename"),
):
    """Re-generate and apply a short title to one or all tickets."""
    from claudezilla.title import generate_title

    if not all_ and ticket_id is None:
        console.print("[red]Provide a TICKET-ID or use --all.[/red]")
        raise typer.Exit(1)

    store = _store()
    targets = store.list() if all_ else [_require_ticket(store, ticket_id.upper())]

    for ticket, _ in targets:
        _, body = store.load(ticket.id)
        old_title = ticket.title
        snippet = body.split("\n\n")[1][:300].strip() if "\n\n" in body else body[:300].strip()
        ticket.title = generate_title(snippet or old_title)
        store.update(ticket, body, git_commit=git_commit)
        console.print(f"[dim]{ticket.id}[/dim]  {old_title!r} → {ticket.title!r}")


# ------------------------------------------------------------------ #
# chat                                                                 #
# ------------------------------------------------------------------ #

@app.command()
def chat(
    ticket_id: str = typer.Argument(..., help="Ticket ID (e.g. CZ-001)"),
    backend: Optional[str] = typer.Option(None, "--backend", "-b", help="Backend override"),
):
    """Interactive chat REPL with the backend about a ticket."""
    from claudezilla.chat import ChatStore, ChatMessage, build_chat_prompt, _now_iso
    from claudezilla.backends import RunRequest

    store = _store()
    ticket, body = _require_ticket(store, ticket_id.upper())
    agent_backend = _resolve_backend(backend, store)

    chat_store = ChatStore(store.root)
    history = chat_store.load(ticket.id)

    # Print existing history
    if history:
        console.print(f"[dim]--- Prior conversation ({len(history)} messages) ---[/dim]")
        for msg in history:
            prefix = "[bold cyan]You[/bold cyan]" if msg.role == "user" else "[bold yellow]Assistant[/bold yellow]"
            console.print(f"{prefix}: {msg.content}\n")
        console.print("[dim]--- End of prior conversation ---[/dim]\n")

    console.print(
        f"[dim]Chatting about[/dim] [bold]{ticket.id}[/bold]  "
        f"[dim](backend: {agent_backend.name})[/dim]\n"
        "[dim]Press Ctrl-C or enter an empty line to exit.[/dim]\n"
    )

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]Exiting chat.[/dim]")
            break

        if not user_input:
            console.print("[dim]Exiting chat.[/dim]")
            break

        user_msg = ChatMessage(role="user", content=user_input, timestamp=_now_iso())
        chat_store.append(ticket.id, user_msg)

        prompt = build_chat_prompt(body, history, user_input)
        request = RunRequest(prompt=prompt, cwd=store.root)

        console.print("[dim]Thinking…[/dim]")
        exit_code = agent_backend.run(request)

        if exit_code != 0:
            console.print(f"[red]Backend exited {exit_code}.[/red]")
            history.append(user_msg)
            continue

        # For agentic backends the response is streamed to stdout.
        # For non-agentic backends the response is also printed to stdout.
        # Either way we record a placeholder so history shows the turn occurred.
        assistant_msg = ChatMessage(
            role="assistant",
            content="[Response printed to terminal]",
            timestamp=_now_iso(),
        )
        chat_store.append(ticket.id, assistant_msg)
        history.append(user_msg)
        history.append(assistant_msg)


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

    notes_map: dict[str, str] = {
        "ollama":      f"host={config.ollama.host}  model={config.ollama.model}",
        "custom":      config.custom.command or "[dim](no command configured)[/dim]",
        "claude-code": "https://claude.ai/code",
        "opencode":    "https://opencode.ai",
    }

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("Name", min_width=12)
    table.add_column("Available", min_width=10)
    table.add_column("Agentic", min_width=8)
    table.add_column("Notes")

    for name in sorted(REGISTRY):
        cls = REGISTRY[name]
        try:
            if name == "custom":
                instance = cls(command_template=config.custom.command or "echo {prompt}")
            elif name == "ollama":
                instance = cls(host=config.ollama.host, model=config.ollama.model)
            else:
                instance = cls()
            avail, agentic = instance.available(), instance.is_agentic
        except Exception:
            avail, agentic = False, True

        label = f"[bold]{name}[/bold] [dim](default)[/dim]" if name == default_name else name
        table.add_row(
            label,
            "[green]✓[/green]" if avail else "[red]✗[/red]",
            "[cyan]yes[/cyan]" if agentic else "[dim]no[/dim]",
            notes_map.get(name, ""),
        )
    console.print(table)


# ------------------------------------------------------------------ #
# list-agents                                                          #
# ------------------------------------------------------------------ #

@app.command(name="list-agents")
def list_agents():
    """List all background agent processes."""
    from claudezilla.agents_registry import AgentsRegistry

    store = _store()
    registry = AgentsRegistry(store.root)
    records = registry.list()

    if not records:
        console.print("[dim]No agents found.[/dim]")
        return

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("ID", min_width=24)
    table.add_column("Ticket", min_width=7)
    table.add_column("Type", min_width=10)
    table.add_column("Status", min_width=8)
    table.add_column("Backend", min_width=11)
    table.add_column("Started", style="dim", min_width=10)

    for rec in records:
        status = registry.status(rec)
        status_str = {
            "running":        "[cyan]running[/cyan]",
            "quota_exceeded": "[bold red]quota_exceeded[/bold red]",
            "complete":       "[green]complete[/green]",
        }.get(status, f"[dim]{status}[/dim]")

        try:
            started = datetime.fromisoformat(rec.started_at).strftime("%Y-%m-%d %H:%M")
        except Exception:
            started = rec.started_at[:16]

        table.add_row(rec.id, rec.ticket_id, rec.type, status_str, rec.backend, started)

    console.print(table)
    console.print(
        "\n[dim]View output: [bold]cz show-agent-output <id>[/bold]  "
        "or  [bold]cz show-agent-output <id> --follow[/bold][/dim]"
    )


# ------------------------------------------------------------------ #
# show-agent-output                                                    #
# ------------------------------------------------------------------ #

@app.command(name="show-agent-output")
def show_agent_output(
    agent_id: str = typer.Argument(..., help="Agent ID (from cz list-agents)"),
    follow: bool = typer.Option(False, "--follow", "-f", help="Tail output while running"),
):
    """Display or tail the log of a background agent."""
    from claudezilla.agents_registry import AgentsRegistry

    store = _store()
    registry = AgentsRegistry(store.root)

    try:
        record = registry.load(agent_id)
    except FileNotFoundError:
        console.print(f"[red]Agent {agent_id!r} not found.[/red]")
        raise typer.Exit(1)

    log_path = store.root / record.log_path
    if not log_path.exists():
        console.print(f"[dim]Log file not yet created: {log_path}[/dim]")
        return

    if not follow:
        console.print(log_path.read_text(encoding="utf-8", errors="replace"))
        return

    # Tail mode: stream new lines while the agent is running
    with log_path.open("r", encoding="utf-8", errors="replace") as f:
        console.print(f.read(), end="")
        while registry.status(record) == "running":
            chunk = f.read()
            if chunk:
                console.print(chunk, end="")
            else:
                time.sleep(0.1)
        # Flush any remaining output after process exits
        remainder = f.read()
        if remainder:
            console.print(remainder, end="")


# ------------------------------------------------------------------ #
# approvals                                                            #
# ------------------------------------------------------------------ #

@app.command()
def approvals(
    all_: bool = typer.Option(False, "--all", "-a", help="Show all (including resolved)"),
):
    """List pending approval requests from agents."""
    from claudezilla.approvals import ApprovalsStore

    store = _store()
    ap_store = ApprovalsStore(store.root)
    reqs = ap_store.list_all() if all_ else ap_store.list_pending()

    if not reqs:
        console.print("[dim]No pending approvals.[/dim]")
        return

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("ID", min_width=8)
    table.add_column("Ticket", min_width=7)
    table.add_column("Action", min_width=20)
    table.add_column("Status", min_width=8)
    table.add_column("Description")

    STATUS_COLORS_AP = {
        "pending":  "[yellow]pending[/yellow]",
        "approved": "[green]approved[/green]",
        "denied":   "[red]denied[/red]",
    }

    for req in reqs:
        table.add_row(
            req.id,
            req.ticket_id,
            req.action,
            STATUS_COLORS_AP.get(req.status, req.status),
            req.description[:60],
        )
    console.print(table)


@app.command(name="approve-action")
def approve_action(
    approval_id: str = typer.Argument(..., help="Approval request ID"),
):
    """Approve a pending agent action request."""
    from claudezilla.approvals import ApprovalsStore

    store = _store()
    try:
        req = ApprovalsStore(store.root).respond(approval_id, approved=True)
        console.print(f"[green]Approved[/green] action {req.action!r} ({req.id}). Agent may proceed.")
    except FileNotFoundError:
        console.print(f"[red]Approval {approval_id!r} not found.[/red]")
        raise typer.Exit(1)


@app.command(name="deny-action")
def deny_action(
    approval_id: str = typer.Argument(..., help="Approval request ID"),
):
    """Deny a pending agent action request."""
    from claudezilla.approvals import ApprovalsStore

    store = _store()
    try:
        req = ApprovalsStore(store.root).respond(approval_id, approved=False)
        console.print(f"[red]Denied[/red] action {req.action!r} ({req.id}).")
    except FileNotFoundError:
        console.print(f"[red]Approval {approval_id!r} not found.[/red]")
        raise typer.Exit(1)


@app.command(name="request-approval")
def request_approval(
    ticket_id: str = typer.Argument(...),
    action: str = typer.Argument(..., help="Short action label"),
    description: str = typer.Argument(..., help="What this action will do"),
):
    """(Agent command) File an approval request and print the request ID."""
    from claudezilla.approvals import ApprovalsStore

    store = _store()
    req = ApprovalsStore(store.root).request(ticket_id.upper(), action, description)
    # Print machine-readable ID on its own line so agents can parse it
    print(req.id)
    console.print(
        f"[yellow]Approval requested[/yellow]: {req.id}\n"
        f"Human can approve with: [bold]cz approve-action {req.id}[/bold]"
    )


@app.command(name="check-approval")
def check_approval(
    approval_id: str = typer.Argument(..., help="Approval request ID"),
):
    """(Agent command) Check approval status. Exits 0=approved, 1=denied, 2=pending."""
    from claudezilla.approvals import ApprovalsStore

    store = _store()
    try:
        response = ApprovalsStore(store.root).get_response(approval_id)
    except FileNotFoundError:
        console.print("not_found")
        raise typer.Exit(3)

    if response is True:
        print("approved")
        raise typer.Exit(0)
    elif response is False:
        print("denied")
        raise typer.Exit(1)
    else:
        print("pending")
        raise typer.Exit(2)


# ------------------------------------------------------------------ #
# check-usage                                                          #
# ------------------------------------------------------------------ #

@app.command(name="check-usage")
def check_usage(
    backend: Optional[str] = typer.Option(None, "--backend", "-b", help="Backend to check (default: configured)"),
    all_backends: bool = typer.Option(False, "--all", "-a", help="Check all registered backends"),
):
    """Check whether configured backend(s) have remaining daily quota."""
    from claudezilla.backends import REGISTRY
    from claudezilla.config import load_config, backend_from_config

    store = _store()
    config = load_config(store.root)

    if all_backends:
        names = sorted(REGISTRY)
    elif backend:
        names = [backend]
    else:
        names = [config.backend]

    table = Table(show_header=True, header_style="bold", box=None, padding=(0, 2))
    table.add_column("Backend", min_width=12)
    table.add_column("Installed", min_width=10)
    table.add_column("Quota", min_width=16)

    any_available = False
    for name in names:
        try:
            instance = backend_from_config(config, override=name)
        except ValueError:
            table.add_row(name, "[red]✗ unknown[/red]", "[dim]—[/dim]")
            continue

        installed = instance.available()
        quota = instance.quota_available()

        if quota is True:
            quota_str = "[green]✓ available[/green]"
            any_available = True
        elif quota is False:
            quota_str = "[bold red]✗ exhausted[/bold red]"
        else:
            quota_str = "[dim]? unknown[/dim]"
            if installed:
                any_available = True  # assume ok if unknown

        table.add_row(
            name,
            "[green]✓[/green]" if installed else "[red]✗[/red]",
            quota_str,
        )

    console.print(table)
    if not any_available:
        console.print("[bold red]All reachable backends have exhausted their quota.[/bold red]")
        raise typer.Exit(1)


# ------------------------------------------------------------------ #
# ui                                                                   #
# ------------------------------------------------------------------ #

@app.command()
def ui(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8765, help="Bind port"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on file change"),
):
    """Launch the claudezilla web UI."""
    from claudezilla.ui.app import start
    start(host=host, port=port, reload=reload)


if __name__ == "__main__":
    app()
