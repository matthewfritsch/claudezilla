"""Backends page — probe and display all configured backends."""

from __future__ import annotations

from nicegui import ui

from claudezilla.ui.store import get_config


def build_backends_page() -> None:
    from claudezilla.backends import REGISTRY

    config = get_config()
    default_name = config.backend

    notes_map: dict[str, str] = {
        "ollama": f"host={config.ollama.host}  model={config.ollama.model}",
        "custom": config.custom.command or "(no command configured)",
        "claude-code": "https://claude.ai/code",
        "opencode": "https://opencode.ai",
    }

    container = ui.column().classes("w-full gap-4")

    def _refresh() -> None:
        container.clear()
        with container:
            _render()

    def _render() -> None:
        rows = []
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

            rows.append({
                "name": name,
                "default": name == default_name,
                "available": avail,
                "agentic": agentic,
                "notes": notes_map.get(name, ""),
            })

        columns = [
            {"name": "name", "label": "Name", "field": "name", "align": "left"},
            {"name": "available", "label": "Available", "field": "available", "align": "center"},
            {"name": "agentic", "label": "Agentic", "field": "agentic", "align": "center"},
            {"name": "notes", "label": "Notes", "field": "notes", "align": "left"},
        ]

        table = ui.table(columns=columns, rows=rows, row_key="name").classes("w-full")

        table.add_slot("body-cell-name", """
            <q-td :props="props">
                <span class="font-bold">{{ props.value }}</span>
                <q-badge v-if="props.row.default" color="blue" label="default" class="ml-2" />
            </q-td>
        """)
        table.add_slot("body-cell-available", """
            <q-td :props="props" class="text-center">
                <q-icon :name="props.value ? 'check_circle' : 'cancel'"
                        :color="props.value ? 'green' : 'red'" size="sm" />
            </q-td>
        """)
        table.add_slot("body-cell-agentic", """
            <q-td :props="props" class="text-center">
                <q-badge :color="props.value ? 'cyan' : 'grey'"
                         :label="props.value ? 'yes' : 'no'" />
            </q-td>
        """)

    with ui.row().classes("items-center gap-4 mb-2"):
        ui.label("Backends").classes("text-2xl font-bold")
        ui.button("Refresh", icon="refresh", on_click=_refresh).props("flat")

    _render()
