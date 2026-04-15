"""Agent output page — live-tails the log file for a background agent."""

from __future__ import annotations

import json

from nicegui import ui

from claudezilla.ui.store import get_store


def _format_jsonl_line(line: str) -> str | None:
    """Convert a stream-json event line to a human-readable string, or None to skip."""
    line = line.strip()
    if not line:
        return None
    try:
        ev = json.loads(line)
    except json.JSONDecodeError:
        return line + "\n"

    ev_type = ev.get("type", "")

    if ev_type == "system":
        if ev.get("subtype") == "init":
            return "[session started]\n"
        return None

    if ev_type == "assistant":
        content = ev.get("message", {}).get("content", [])
        parts = []
        for block in content:
            btype = block.get("type")
            if btype == "tool_use":
                name = block.get("name", "?")
                inp = block.get("input", {})
                preview = next(iter(inp.values()), "") if inp else ""
                if isinstance(preview, str) and len(preview) > 100:
                    preview = preview[:100] + "…"
                parts.append(f"[{name}] {preview}")
            elif btype == "text":
                text = block.get("text", "").strip()
                if text:
                    parts.append(text)
        return ("\n".join(parts) + "\n") if parts else None

    if ev_type == "user":
        content = ev.get("message", {}).get("content", [])
        for block in content:
            if block.get("type") == "tool_result":
                inner = block.get("content", "")
                if isinstance(inner, list):
                    inner = " ".join(c.get("text", "") for c in inner if c.get("type") == "text")
                if isinstance(inner, str):
                    inner = inner.strip()
                    if len(inner) > 300:
                        inner = inner[:300] + "…"
                    if inner:
                        return f"  → {inner}\n"
        return None

    if ev_type == "result":
        result = ev.get("result", "").strip()
        return f"\n[done] {result}\n" if result else None

    return None


def build_agent_output_page(agent_id: str) -> None:
    store = get_store()

    with ui.column().classes("w-full gap-4"):
        # Header row
        with ui.row().classes("items-center gap-3"):
            ui.button(icon="arrow_back", on_click=lambda: ui.navigate.to("/agents")).props("flat round")
            header_label = ui.label(agent_id).classes("text-2xl font-bold")
            status_badge = ui.badge("loading…", color="grey")

        meta_row = ui.row().classes("text-sm text-grey-6 gap-4")
        log_widget = ui.log().classes("w-full font-mono text-xs").style("height: 70vh;")

    try:
        from claudezilla.agents_registry import AgentsRegistry
        registry = AgentsRegistry(store.root)
        record = registry.load(agent_id)
    except FileNotFoundError:
        log_widget.push(f"Agent {agent_id!r} not found.\n")
        status_badge.set_text("not found")
        return

    log_path = store.root / record.log_path

    header_label.set_text(f"{agent_id} — {record.ticket_id}")
    with meta_row:
        ui.label(f"Type: {record.type}")
        ui.label(f"Backend: {record.backend}")
        ui.link(f"Ticket: {record.ticket_id}", f"/ticket/{record.ticket_id}").classes("text-primary")

    state: dict = {"offset": 0, "initial_read_done": False, "line_buf": ""}
    timer: ui.timer | None = None

    def _update_status() -> None:
        status = registry.status(record)
        if status == "running":
            status_badge.props("color=cyan")
        else:
            status_badge.props("color=light-green")
        status_badge.set_text(status)

    def _tail() -> None:
        _update_status()

        if not log_path.exists():
            return

        chunk = b""
        try:
            with log_path.open("rb") as f:
                f.seek(state["offset"])
                chunk = f.read()
                if chunk:
                    state["offset"] = f.tell()
        except OSError:
            return

        if chunk:
            text = state["line_buf"] + chunk.decode("utf-8", errors="replace")
            lines = text.splitlines(keepends=True)
            # Buffer an incomplete final line until the next tick
            if lines and not lines[-1].endswith("\n"):
                state["line_buf"] = lines.pop()
            else:
                state["line_buf"] = ""
            parts = [_format_jsonl_line(ln) for ln in lines]
            output = "".join(p for p in parts if p is not None)
            if output:
                log_widget.push(output)

        # Stop the timer once agent is done and we've read everything
        current_status = registry.status(record)
        if current_status != "running" and not chunk:
            if timer is not None:
                timer.cancel()

    _tail()
    timer = ui.timer(interval=1.0, callback=_tail)
