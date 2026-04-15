"""Tickets list page."""

from __future__ import annotations

from nicegui import ui

from claudezilla.ticket import TicketStatus, STATUS_COLORS, STATUS_UI_COLORS
from claudezilla.ui.store import get_store


def build_tickets_page() -> None:
    store = get_store()

    with ui.column().classes("w-full gap-4"):
        with ui.row().classes("items-center gap-4"):
            ui.label("Tickets").classes("text-2xl font-bold")
            status_filter = ui.select(
                options={"": "All"} | {s.value: s.value.replace("_", " ").title() for s in TicketStatus},
                value="",
                label="Status",
            ).classes("w-48")
            ui.button("Refresh", icon="refresh", on_click=lambda: _refresh()).props("flat")

        table_container = ui.column().classes("w-full")

    def _refresh() -> None:
        table_container.clear()
        with table_container:
            _render_table()

    def _render_table() -> None:
        filter_val = status_filter.value
        filter_status = TicketStatus(filter_val) if filter_val else None
        tickets = store.list(status=filter_status)

        if not tickets:
            ui.label("No tickets found.").classes("text-grey-6 italic mt-4")
            return

        columns = [
            {"name": "id", "label": "ID", "field": "id", "align": "left", "sortable": True},
            {"name": "status", "label": "Status", "field": "status", "align": "left", "sortable": True},
            {"name": "title", "label": "Title", "field": "title", "align": "left"},
            {"name": "created", "label": "Created", "field": "created", "align": "left", "sortable": True},
        ]
        rows = [
            {
                "id": t.id,
                "status": t.status.value,
                "status_color": STATUS_UI_COLORS.get(t.status.value, "grey"),
                "title": t.title,
                "created": t.created.strftime("%Y-%m-%d"),
            }
            for t, _ in tickets
        ]

        table = ui.table(columns=columns, rows=rows, row_key="id").classes("w-full")
        table.add_slot("body-cell-status", r"""
            <q-td :props="props">
                <q-badge :color="({'draft':'grey','pending_approval':'amber','approved':'green','in_progress':'cyan','needs_reapproval':'red','complete':'light-green','closed':'grey','wont_complete':'red'})[props.value] || 'grey'">
                    {{ props.value.replace(/_/g, ' ') }}
                </q-badge>
            </q-td>
        """)
        table.add_slot("body-cell-id", """
            <q-td :props="props">
                <a :href="'/ticket/' + props.value" class="text-primary cursor-pointer font-bold">
                    {{ props.value }}
                </a>
            </q-td>
        """)

    status_filter.on("update:model-value", lambda _: _refresh())
    ui.timer(5.0, _refresh)
    _refresh()
