"""Agents list page — shows all background agent records for the current project."""

from __future__ import annotations

from datetime import datetime

from nicegui import ui

from claudezilla.ui.store import get_store


def build_agents_page() -> None:
    store = get_store()

    with ui.column().classes("w-full gap-4"):
        with ui.row().classes("items-center gap-3"):
            ui.label("Agents").classes("text-2xl font-bold")
            refresh_btn = ui.button(icon="refresh", on_click=lambda: _refresh()).props("flat round")

        ui.label("Background agent processes for this project.").classes("text-grey-6")

        table_container = ui.column().classes("w-full")

    timer: ui.timer | None = None

    def _refresh() -> None:
        from claudezilla.agents_registry import AgentsRegistry

        registry = AgentsRegistry(store.root)
        records = registry.list()

        table_container.clear()
        with table_container:
            if not records:
                ui.label("No agents found.").classes("text-grey-5 italic")
                return

            columns = [
                {"name": "id", "label": "ID", "field": "id", "align": "left"},
                {"name": "ticket_id", "label": "Ticket", "field": "ticket_id", "align": "left"},
                {"name": "type", "label": "Type", "field": "type", "align": "left"},
                {"name": "status", "label": "Status", "field": "status", "align": "left"},
                {"name": "backend", "label": "Backend", "field": "backend", "align": "left"},
                {"name": "started", "label": "Started", "field": "started", "align": "left"},
            ]

            rows = []
            any_running = False
            for rec in records:
                status = registry.status(rec)
                if status == "running":
                    any_running = True
                try:
                    started = datetime.fromisoformat(rec.started_at).strftime("%Y-%m-%d %H:%M")
                except Exception:
                    started = rec.started_at[:16]
                rows.append({
                    "id": rec.id,
                    "ticket_id": rec.ticket_id,
                    "type": rec.type,
                    "status": status,
                    "backend": rec.backend,
                    "started": started,
                })

            tbl = ui.table(columns=columns, rows=rows, row_key="id").classes("w-full")
            tbl.add_slot("body-cell-id", r'''
                <q-td :props="props">
                    <a :href="'/agent/' + props.value" class="text-primary">{{ props.value }}</a>
                </q-td>
            ''')
            tbl.add_slot("body-cell-status", r'''
                <q-td :props="props">
                    <q-badge :color="props.value === 'running' ? 'cyan' : 'light-green'">
                        {{ props.value }}
                    </q-badge>
                </q-td>
            ''')

            if not any_running and timer is not None:
                timer.cancel()

    _refresh()

    # Auto-refresh every 3 seconds while agents are running
    timer = ui.timer(interval=3.0, callback=_refresh)
