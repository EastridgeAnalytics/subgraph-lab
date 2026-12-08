"""Packs: each use case is a folder under `lab/packs/`, on when `LAB_PACKS` names it (decision 57; pages 00 and 09).

`LAB_PACKS` defaults to `fraud`: the fraud example (pages 01 to 06) is on and the next-action pack (page 09) is off;
`LAB_PACKS=fraud,next_action` turns both on. A pack brings its own graph schema, frames, staged shapes, push and retract,
and builds them on the lab's generic helpers (`lab.common`, `lab.roundtrip`, the Relate CLI wrapper, the Bolt session,
the settings). The core never imports a pack by name: this module is the one place that loads one, and the core asks it
for routes, MCP tools and the default pack's hooks.

The default pack is the first pack on whose package says `LAB_RUNS = True` (the fraud example's does). Its runs are the
lab's own runs: `lab.Run` and `lab.run()`, `/api/runs`, the worker, `python -m lab run` and `python -m lab push`. Its
routes go where the lab has always listed them, around the core's run routes, its MCP tools come first and its
instructions are the server's. Each other pack's routes and tools come after, in `LAB_PACKS` order.

A pack module `lab.packs.<name>` has `api.routes.register(app, state)` and `api.mcp_tools.tools(state)`. The default pack
also has `run` (`Run`, `RunView`, `run`), `pipeline` (`resume`, `run_file`), `api.push_cli` (`push_command`) and
`api.mcp_tools.INSTRUCTIONS`. None may import a pack's heavy dependencies at import time.
"""
from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, NamedTuple

from pydantic import BaseModel

from lab.settings import Settings, get_settings

if TYPE_CHECKING:
    from fastapi import FastAPI
    from starlette.routing import BaseRoute

KNOWN: dict[str, str] = {"fraud": "lab.packs.fraud", "next_action": "lab.packs.next_action"}

# The MCP server's instructions when no pack holds the lab's runs.
CORE_INSTRUCTIONS = ("subgraph-lab: the tools of the packs LAB_PACKS turns on. Read the subgraph itself through Relate's "
                     "own MCP server, read-only.")


class PackTool(NamedTuple):
    """One MCP tool a pack adds: its name, input and output models, description, and the call."""

    name: str
    model_in: type[BaseModel]
    model_out: type[BaseModel]
    call: Callable[[Any], BaseModel]
    description: str


def enabled(settings: Settings | None = None) -> list[str]:
    """The packs turned on. A name the lab does not know is an error that names it and the ones it knows."""
    names = (settings or get_settings()).pack_names
    unknown = [n for n in names if n not in KNOWN]
    if unknown:
        raise ValueError(f"LAB_PACKS names {unknown}, which the lab does not know; known packs: {sorted(KNOWN)}")
    return list(dict.fromkeys(names))


def default(settings: Settings | None = None) -> str | None:
    """The pack whose runs are the lab's own: the first one on whose package says `LAB_RUNS = True`, or None."""
    for name in enabled(settings):
        if getattr(importlib.import_module(KNOWN[name]), "LAB_RUNS", False):
            return name
    return None


def default_hook(module: str, name: str, settings: Settings | None = None) -> Any:
    """`name` from the default pack's `module`, looked up now (so a test can patch it there): `default_hook("run", "Run")`
    is the class of the lab's runs. `RunNotReady` (409) when no pack that holds the lab's runs is on."""
    pack = default(settings)
    if pack is None:
        from lab.common.errors import RunNotReady

        raise RunNotReady(f"no pack that runs the lab's own runs is on (LAB_PACKS={(settings or get_settings()).packs!r}); "
                            "the fraud example is that pack: add fraud to LAB_PACKS")
    return getattr(importlib.import_module(f"{KNOWN[pack]}.{module}"), name)


def _in_order(settings: Settings | None) -> list[str]:
    """The packs on, the default first, then the others in `LAB_PACKS` order."""
    first = default(settings)
    return ([first] if first else []) + [n for n in enabled(settings) if n != first]


def default_routes(app: FastAPI, state: Any, settings: Settings | None = None) -> tuple[list[BaseRoute], list[BaseRoute]]:
    """The default pack's REST routes, made by `app` and taken off its route list again, as two lists for
    `lab.api.app.create_app` to put back where the lab has always listed them: those on the lab as a whole (before the
    core's run routes) and those on one run, under `/api/runs/{run_id}/` (after them). Both empty when no pack that
    holds the lab's runs is on."""
    pack = default(settings)
    if pack is None:
        return [], []
    before = len(app.router.routes)
    importlib.import_module(f"{KNOWN[pack]}.api.routes").register(app, state)
    made = app.router.routes[before:]
    del app.router.routes[before:]
    one_run = [r for r in made if getattr(r, "path", "").startswith("/api/runs/{run_id}/")]
    return [r for r in made if r not in one_run], one_run


def register_routes(app: FastAPI, state: Any, settings: Settings | None = None) -> list[str]:
    """Add each enabled pack's REST routes to `app`, but the default pack's (`default_routes` has those). Returns the packs
    added. Called by `lab.api.app.create_app` before the MCP routes and the built app, so a pack route is matched before
    the app's catch-all."""
    added = []
    first = default(settings)
    for name in enabled(settings):
        if name == first:
            continue
        importlib.import_module(f"{KNOWN[name]}.api.routes").register(app, state)
        added.append(name)
    return added


def mcp_tools(state: Any, settings: Settings | None = None) -> list[PackTool]:
    """Every enabled pack's MCP tools: the default pack's first, then each other pack's in `LAB_PACKS` order. Called by
    `lab.api.mcp_tools.build_mcp`."""
    tools: list[PackTool] = []
    for name in _in_order(settings):
        tools += importlib.import_module(f"{KNOWN[name]}.api.mcp_tools").tools(state)
    return tools


def instructions(settings: Settings | None = None) -> str:
    """The MCP server's instructions: the default pack's, else `CORE_INSTRUCTIONS`."""
    pack = default(settings)
    if pack is None:
        return CORE_INSTRUCTIONS
    return importlib.import_module(f"{KNOWN[pack]}.api.mcp_tools").INSTRUCTIONS
