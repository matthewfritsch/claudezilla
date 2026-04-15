"""Investigate page — submit a problem and stream agent output."""

from __future__ import annotations

from datetime import datetime, timezone

from nicegui import ui

from claudezilla.ui.store import get_store, get_config


def build_investigate_page() -> None:
    from claudezilla.backends import REGISTRY

    store = get_store()
    config = get_config()

    with ui.column().classes("w-full gap-4"):
        ui.label("Investigate").classes("text-2xl font-bold")
        ui.label("Describe a problem and launch an investigation agent.").classes("text-grey-6")

        problem_input = ui.textarea(label="Problem description", placeholder="What should be investigated?").classes("w-full")

        backend_sel = ui.select(
            options=sorted(REGISTRY.keys()),
            value=config.backend,
            label="Backend",
        ).classes("w-64")

        result_container = ui.column().classes("w-full gap-2")

        async def _submit() -> None:
            import asyncio
            from claudezilla.ticket import Ticket, TicketStatus, new_ticket_body
            from claudezilla.agent import run_investigation, run_investigation_background
            from claudezilla.context import load_relevant_context, format_context_block
            from claudezilla.title import generate_title

            problem = problem_input.value.strip()
            if not problem:
                ui.notify("Please enter a problem description.", color="red")
                return

            result_container.clear()
            with result_container:
                log = ui.log().classes("w-full h-64 font-mono text-xs")
                status_label = ui.label("Running investigation…").classes("text-grey-6 italic")

            log.push("[claudezilla] Generating title…\n")

            bname = backend_sel.value
            try:
                if bname == "custom":
                    backend = REGISTRY["custom"](command_template=config.custom.command or "echo {prompt}")
                elif bname == "ollama":
                    backend = REGISTRY["ollama"](host=config.ollama.host, model=config.ollama.model)
                else:
                    backend = REGISTRY[bname]()
            except Exception as exc:
                ui.notify(str(exc), color="red")
                return

            title = await asyncio.to_thread(generate_title, problem)
            ticket_id = store.next_id()
            ticket = Ticket(
                id=ticket_id,
                title=title,
                status=TicketStatus.DRAFT,
                created=datetime.now(timezone.utc),
            )
            body = new_ticket_body(problem)
            ticket_path = store.save(ticket, body)

            log.push(f"[claudezilla] Ticket: {ticket_id} — {title}\n")
            log.push(f"[claudezilla] File: {ticket_path}\n")
            log.push(f"[claudezilla] Backend: {bname}\n")
            log.push("[claudezilla] Starting investigation…\n")

            context_tickets = await asyncio.to_thread(load_relevant_context, store, problem)
            context_block = format_context_block(context_tickets)
            if context_tickets:
                log.push(f"[claudezilla] Context: {len(context_tickets)} related ticket(s) loaded.\n")

            if hasattr(backend, "run_background"):
                record = await asyncio.to_thread(
                    run_investigation_background, problem, ticket, ticket_path, context_block, store.root, backend
                )
                if record is None:
                    log.push("[claudezilla] Background spawn failed.\n")
                    status_label.set_text("Background spawn failed.")
                    ui.notify("Background spawn failed.", color="red")
                    return
                log.push(f"[claudezilla] Agent started (PID {record.pid}). Redirecting to output…\n")
                ui.navigate.to(f"/agent/{record.id}")
            else:
                log.push("[claudezilla] Backend does not support background mode — running in foreground.\n")
                exit_code = await asyncio.to_thread(
                    run_investigation, problem, ticket, ticket_path, context_block, store.root, backend
                )
                if exit_code == 0:
                    log.push("[claudezilla] Investigation complete.\n")
                    status_label.set_text("")
                    with result_container:
                        ui.label("Investigation complete!").classes("text-green-600 font-semibold")
                        ui.link(f"View ticket {ticket_id}", f"/ticket/{ticket_id}").classes("text-primary")
                else:
                    log.push(f"[claudezilla] Agent exited {exit_code}.\n")
                    status_label.set_text(f"Agent exited with code {exit_code}.")
                    ui.notify(f"Agent exited {exit_code}.", color="red")

        ui.button("Investigate", icon="search", on_click=_submit, color="primary")

        result_container  # already declared above
