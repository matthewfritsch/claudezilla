"""NiceGUI application — wires pages and starts the server."""

from __future__ import annotations

from nicegui import ui

from claudezilla.ui.store import get_config


def _sidebar() -> None:
    config = get_config()
    with ui.column().classes("h-full gap-1 py-4 px-3 min-w-48 bg-grey-2"):
        ui.label("claudezilla").classes("text-xl font-bold text-primary mb-4 px-2")
        _nav_item("Tickets", "/", "list")
        _nav_item("Investigate", "/investigate", "search")
        _nav_item("Agents", "/agents", "smart_toy")
        _nav_item("Backends", "/backends", "settings")
        ui.separator().classes("my-2")
        with ui.row().classes("items-center gap-2 px-2 text-sm text-grey-6"):
            ui.icon("hub", size="xs")
            ui.label(f"Backend: {config.backend}")


def _nav_item(label: str, path: str, icon: str) -> None:
    with ui.link(target=path).classes("no-underline w-full"):
        with ui.row().classes("items-center gap-2 px-2 py-2 rounded hover:bg-grey-3 cursor-pointer w-full"):
            ui.icon(icon, size="sm").classes("text-grey-7")
            ui.label(label).classes("text-grey-8")


@ui.page("/")
def page_tickets():
    from claudezilla.ui.pages.tickets import build_tickets_page
    with ui.row().classes("w-full h-screen"):
        _sidebar()
        with ui.column().classes("flex-1 p-6 overflow-auto"):
            build_tickets_page()


@ui.page("/ticket/{ticket_id}")
def page_detail(ticket_id: str):
    from claudezilla.ui.pages.detail import build_detail_page
    with ui.row().classes("w-full h-screen"):
        _sidebar()
        with ui.column().classes("flex-1 p-6 overflow-auto"):
            build_detail_page(ticket_id)


@ui.page("/investigate")
def page_investigate():
    from claudezilla.ui.pages.investigate import build_investigate_page
    with ui.row().classes("w-full h-screen"):
        _sidebar()
        with ui.column().classes("flex-1 p-6 overflow-auto"):
            build_investigate_page()


@ui.page("/agents")
def page_agents():
    from claudezilla.ui.pages.agents import build_agents_page
    with ui.row().classes("w-full h-screen"):
        _sidebar()
        with ui.column().classes("flex-1 p-6 overflow-auto"):
            build_agents_page()


@ui.page("/agent/{agent_id}")
def page_agent_output(agent_id: str):
    from claudezilla.ui.pages.agent_output import build_agent_output_page
    with ui.row().classes("w-full h-screen"):
        _sidebar()
        with ui.column().classes("flex-1 p-6 overflow-auto"):
            build_agent_output_page(agent_id)


@ui.page("/backends")
def page_backends():
    from claudezilla.ui.pages.backends import build_backends_page
    with ui.row().classes("w-full h-screen"):
        _sidebar()
        with ui.column().classes("flex-1 p-6 overflow-auto"):
            build_backends_page()


def start(host: str = "127.0.0.1", port: int = 8765, reload: bool = False) -> None:
    ui.run(
        host=host,
        port=port,
        reload=reload,
        title="claudezilla",
        favicon="🦎",
        dark=None,
    )
