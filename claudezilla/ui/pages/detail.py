"""Ticket detail page."""

from __future__ import annotations

from nicegui import ui

from claudezilla.chat import ChatStore, build_chat_prompt, ChatMessage, _now_iso
from claudezilla.ticket import TicketStatus, STATUS_UI_COLORS
from claudezilla.ui.store import get_store, get_config


def build_detail_page(ticket_id: str) -> None:
    store = get_store()
    state: dict = {}

    page_container = ui.column().classes("w-full gap-4")

    def _load() -> None:
        try:
            ticket, body = store.load(ticket_id.upper())
        except FileNotFoundError:
            page_container.clear()
            with page_container:
                ui.label(f"Ticket {ticket_id!r} not found.").classes("text-red-500")
            return
        state["ticket"] = ticket
        state["body"] = body
        _render()

    def _render() -> None:
        page_container.clear()
        ticket = state["ticket"]
        body = state["body"]

        with page_container:
            # Header row
            with ui.row().classes("items-center gap-3"):
                ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/")).props("flat round")
                ui.label(f"{ticket.id} — {ticket.title}").classes("text-2xl font-bold")
                ui.badge(
                    ticket.status.value.replace("_", " ").title(),
                    color=STATUS_UI_COLORS.get(ticket.status.value, "grey"),
                )

            # Two-column layout: metadata + body
            with ui.row().classes("w-full gap-6 items-start"):
                # Left: metadata card
                with ui.card().classes("min-w-64 shrink-0"):
                    ui.label("Metadata").classes("font-semibold text-lg mb-2")
                    _meta_row("Created", ticket.created.strftime("%Y-%m-%d %H:%M UTC"))
                    if ticket.approved_at:
                        _meta_row("Approved", ticket.approved_at.strftime("%Y-%m-%d %H:%M UTC"))
                    if ticket.completed_at:
                        _meta_row("Completed", ticket.completed_at.strftime("%Y-%m-%d %H:%M UTC"))
                    if ticket.closed_at:
                        _meta_row("Closed", ticket.closed_at.strftime("%Y-%m-%d %H:%M UTC"))
                    if ticket.tags:
                        _meta_row("Tags", ", ".join(ticket.tags))
                    if ticket.branch:
                        _meta_row("Branch", ticket.branch)
                    if ticket.worktree:
                        _meta_row("Worktree", ticket.worktree)

                # Right: markdown body
                with ui.column().classes("flex-1 min-w-0"):
                    ui.markdown(body).classes("prose max-w-none")

            # Action bar
            _render_actions(ticket, body)

    def _meta_row(label: str, value: str) -> None:
        with ui.row().classes("gap-2 text-sm"):
            ui.label(label + ":").classes("font-medium text-grey-6 w-24 shrink-0")
            ui.label(value).classes("break-all")

    def _render_actions(ticket, body) -> None:
        with ui.row().classes("gap-2 flex-wrap mt-2"):

            # Approve
            if ticket.can_transition_to(TicketStatus.APPROVED):
                ui.button("Approve", icon="check_circle", color="green",
                          on_click=lambda: _do_approve(ticket, body))

            # Execute
            if ticket.can_transition_to(TicketStatus.IN_PROGRESS):
                ui.button("Execute", icon="play_arrow", color="cyan",
                          on_click=lambda: _open_execute_dialog(ticket, body))

            # Complete
            if ticket.can_transition_to(TicketStatus.COMPLETE):
                ui.button("Complete", icon="task_alt", color="light-green",
                          on_click=lambda: _do_complete(ticket, body))

            # Pivot
            if ticket.can_transition_to(TicketStatus.NEEDS_REAPPROVAL):
                ui.button("Pivot", icon="swap_horiz", color="orange",
                          on_click=lambda: _open_pivot_dialog(ticket, body))

            # Close
            if ticket.can_transition_to(TicketStatus.CLOSED):
                ui.button("Close", icon="archive", color="grey",
                          on_click=lambda: _open_close_dialog(ticket, body))

            # Won't Complete
            if ticket.can_transition_to(TicketStatus.WONT_COMPLETE):
                ui.button("Won't Complete", icon="block", color="red",
                          on_click=lambda: _open_wont_complete_dialog(ticket, body)).props("flat")

            # Comment (any non-closed state)
            if ticket.status != TicketStatus.CLOSED:
                ui.button("Comment", icon="comment", on_click=_open_comment_dialog).props("flat")

            # Chat (any non-closed state)
            if ticket.status != TicketStatus.CLOSED:
                ui.button("Chat", icon="chat", on_click=_open_chat_dialog).props("flat")

    def _do_approve(ticket, body) -> None:
        ticket.transition_to(TicketStatus.APPROVED)
        store.update(ticket, body)
        ui.notify("Approved!", color="green")
        _load()

    def _do_complete(ticket, body) -> None:
        ticket.transition_to(TicketStatus.COMPLETE)
        store.update(ticket, body)
        ui.notify("Marked complete!", color="light-green")
        _load()

    def _open_execute_dialog(ticket, body) -> None:
        from claudezilla.backends import REGISTRY
        from claudezilla.config import backend_from_config

        config = get_config()

        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label("Execute Ticket").classes("text-xl font-bold")
            backend_sel = ui.select(
                options=sorted(REGISTRY.keys()),
                value=config.backend,
                label="Backend",
            ).classes("w-full")
            log_area = ui.log().classes("w-full h-40 font-mono text-xs")

            async def _run() -> None:
                import asyncio
                from claudezilla.agent import run_execution, run_execution_background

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

                ticket.transition_to(TicketStatus.IN_PROGRESS)
                ticket_path = store.update(ticket, body)
                log_area.push(f"[claudezilla] Starting execution via {bname}…\n")

                if hasattr(backend, "run_background") and backend.is_agentic:
                    record = await asyncio.to_thread(
                        run_execution_background, ticket, body, ticket_path, store.root, backend
                    )
                    if record is None:
                        log_area.push("[claudezilla] Spawn failed or backend non-agentic.\n")
                        ui.notify("Execution failed to start.", color="red")
                        return
                    dlg.close()
                    ui.navigate.to(f"/agent/{record.id}")
                else:
                    if not backend.is_agentic:
                        log_area.push(f"[claudezilla] Backend {bname!r} is non-agentic — cannot execute tickets.\n")
                        ui.notify(f"Backend {bname!r} is non-agentic.", color="red")
                        return
                    log_area.push("[claudezilla] Backend does not support background mode — running in foreground.\n")
                    exit_code = await asyncio.to_thread(
                        run_execution, ticket, body, ticket_path, store.root, backend
                    )
                    log_area.push(f"[claudezilla] Agent exited {exit_code}.\n")
                    ui.notify(f"Agent exited {exit_code}.", color="green" if exit_code == 0 else "red")
                    _load()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat")
                ui.button("Execute", icon="play_arrow", color="cyan", on_click=_run)

        dlg.open()

    def _open_pivot_dialog(ticket, body) -> None:
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label("Pivot Ticket").classes("text-xl font-bold")
            reason_input = ui.textarea(label="Reason for pivot").classes("w-full")

            def _submit() -> None:
                reason = reason_input.value.strip()
                if not reason:
                    ui.notify("Reason is required.", color="red")
                    return
                ticket.transition_to(TicketStatus.NEEDS_REAPPROVAL)
                store.update(ticket, body)
                store.append_history(ticket.id, f"**PIVOT REQUESTED**\n\n{reason}\n\nWaiting for re-approval.")
                ui.notify("Pivot recorded.", color="orange")
                dlg.close()
                _load()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat")
                ui.button("Pivot", color="orange", on_click=_submit)

        dlg.open()

    def _open_close_dialog(ticket, body) -> None:
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label("Close Ticket").classes("text-xl font-bold")
            summary_input = ui.textarea(label="Summary (optional)").classes("w-full")

            def _submit() -> None:
                summary = summary_input.value.strip() or "Ticket closed."
                ticket.transition_to(TicketStatus.CLOSED)
                store.update(ticket, body)
                store.append_history(ticket.id, f"**CLOSED**\n\n{summary}")
                ui.notify("Ticket closed.", color="grey")
                dlg.close()
                _load()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat")
                ui.button("Close Ticket", color="grey", on_click=_submit)

        dlg.open()

    def _open_wont_complete_dialog(ticket, body) -> None:
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label("Won't Complete").classes("text-xl font-bold")
            reason_input = ui.textarea(label="Reason (required)").classes("w-full")

            def _submit() -> None:
                reason = reason_input.value.strip()
                if not reason:
                    ui.notify("Reason is required.", color="red")
                    return
                ticket.transition_to(TicketStatus.WONT_COMPLETE)
                store.update(ticket, body)
                store.append_history(ticket.id, f"**WILL NOT COMPLETE**\n\n{reason}")
                ui.notify("Marked as won't complete.", color="red")
                dlg.close()
                _load()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat")
                ui.button("Won't Complete", icon="block", color="red", on_click=_submit)

        dlg.open()

    def _open_comment_dialog() -> None:
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label("Add Comment").classes("text-xl font-bold")
            text_input = ui.textarea(label="Comment").classes("w-full")

            def _submit() -> None:
                text = text_input.value.strip()
                if not text:
                    ui.notify("Comment cannot be empty.", color="red")
                    return
                store.append_history(ticket_id.upper(), text)
                ui.notify("Comment added.", color="positive")
                dlg.close()
                _load()

            with ui.row().classes("w-full justify-end gap-2 mt-2"):
                ui.button("Cancel", on_click=dlg.close).props("flat")
                ui.button("Add Comment", on_click=_submit)

        dlg.open()

    def _open_chat_dialog() -> None:
        from claudezilla.backends import REGISTRY
        from claudezilla.config import backend_from_config

        config = get_config()
        chat_store = ChatStore(store.root)
        ticket = state["ticket"]
        body = state["body"]

        with ui.dialog() as dlg, ui.card().classes("w-2/3 max-w-2xl"):
            ui.label(f"Chat — {ticket.id}").classes("text-xl font-bold")

            # Scrollable message log
            msg_column = ui.column().classes("w-full gap-2 max-h-96 overflow-y-auto")

            def _refresh_messages() -> None:
                msg_column.clear()
                history = chat_store.load(ticket.id)
                with msg_column:
                    if not history:
                        ui.label("No messages yet. Ask the backend anything about this ticket.").classes("text-grey-5 text-sm")
                    for msg in history:
                        if msg.role == "user":
                            with ui.row().classes("w-full justify-end"):
                                ui.label(msg.content).classes(
                                    "bg-blue-100 text-blue-900 rounded-lg px-3 py-2 max-w-lg text-sm"
                                )
                        else:
                            with ui.row().classes("w-full justify-start"):
                                ui.label(msg.content).classes(
                                    "bg-grey-100 text-grey-900 rounded-lg px-3 py-2 max-w-lg text-sm"
                                )

            _refresh_messages()

            # Input row
            input_box = ui.input(placeholder="Ask a question…").classes("flex-1")
            send_spinner = ui.spinner("dots").classes("hidden")

            async def _send_chat() -> None:
                import asyncio

                user_text = input_box.value.strip()
                if not user_text:
                    return

                input_box.value = ""
                send_spinner.classes(remove="hidden")

                history = chat_store.load(ticket.id)
                user_msg = ChatMessage(role="user", content=user_text, timestamp=_now_iso())
                chat_store.append(ticket.id, user_msg)
                history.append(user_msg)
                _refresh_messages()

                bname = config.backend
                try:
                    if bname == "custom":
                        backend = REGISTRY["custom"](command_template=config.custom.command or "echo {prompt}")
                    elif bname == "ollama":
                        backend = REGISTRY["ollama"](host=config.ollama.host, model=config.ollama.model)
                    else:
                        backend = REGISTRY[bname]()
                except Exception as exc:
                    send_spinner.classes(add="hidden")
                    ui.notify(str(exc), color="red")
                    return

                from claudezilla.backends import RunRequest

                prompt = build_chat_prompt(body, history[:-1], user_text)
                request = RunRequest(prompt=prompt, cwd=store.root)

                exit_code, response_text = await asyncio.to_thread(backend.run_capture, request)

                send_spinner.classes(add="hidden")

                if exit_code != 0:
                    ui.notify(f"Backend exited {exit_code}.", color="red")
                    return

                if not response_text:
                    response_text = "(No response captured — check terminal for output.)"

                assistant_msg = ChatMessage(
                    role="assistant",
                    content=response_text,
                    timestamp=_now_iso(),
                )
                chat_store.append(ticket.id, assistant_msg)
                _refresh_messages()

            with ui.row().classes("w-full items-center gap-2 mt-2"):
                input_box.classes("flex-1")
                send_spinner
                ui.button("Send", icon="send", on_click=_send_chat).classes("shrink-0")

            with ui.row().classes("w-full justify-end mt-1"):
                ui.button("Close", on_click=dlg.close).props("flat")

        dlg.open()

    _last_mtime: list[float] = [0.0]

    def _poll() -> None:
        try:
            path = store._find_path(ticket_id.upper())
            mtime = path.stat().st_mtime
        except (FileNotFoundError, RuntimeError):
            return
        if mtime != _last_mtime[0]:
            _last_mtime[0] = mtime
            _load()
            ticket = state.get("ticket")
            if ticket and ticket.status in {
                TicketStatus.COMPLETE, TicketStatus.CLOSED, TicketStatus.WONT_COMPLETE
            }:
                poll_timer.cancel()

    poll_timer = ui.timer(3.0, _poll)
    _load()
