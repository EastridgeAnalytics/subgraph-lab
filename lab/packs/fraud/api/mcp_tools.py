"""The fraud example's nine MCP tools (page 06), on the same functions as its REST routes. `lab.packs.mcp_tools` hands
them to the lab's server first, in the order of `lab.packs.fraud.contracts.tools.TOOLS`, and `INSTRUCTIONS` are the
server's while the example is the default pack.

`apply_push` refuses unless `confirm` is true (A5), before anything is opened. Then, by default, it asks for the push and
sends nothing: a person confirms it (decision 54, `lab.api.ops.request_push`). A failure an agent should read comes back
as a tool error with one plain sentence; the same sentence a route would put in `{"detail": ...}`.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from lab.api import ops as core_ops
from lab.packs import PackTool
from lab.packs.fraud.api import ops
from lab.packs.fraud.contracts.tools import TOOLS

INSTRUCTIONS = (
    "subgraph-lab: pull a slice of the master graph into a run store (egress, queued: poll run_status until "
    "first_pass is done), search it (search_slice), score it (score, queued: poll run_status until score is done), "
    "read the dry-run plan (preview_push), and ask for the push (apply_push, which needs confirm set to the JSON "
    "boolean true and a fresh preview_push; by default it sends nothing and a person confirms the push, and with "
    "LAB_PERSON_CONFIRMS off it pushes). Read the subgraph itself through Relate's own MCP server, read-only."
)


def implementations(state: Any) -> dict[str, Callable[[Any], BaseModel]]:
    """Tool name to the function that does it, taking the tool's input model."""
    return {
        "egress": lambda i: ops.egress(state, i),
        "run_status": lambda i: core_ops.run_status(i.run_id, i.wait_seconds),
        "search_slice": lambda i: ops.search_slice(state, i),
        "score": lambda i: ops.score(state, i.run_id),
        "preview_push": lambda i: ops.review(state, i.run_id),
        "apply_push": lambda i: core_ops.request_push(state, i.run_id, i.confirm),  # decision 54: a person confirms
        "explain_alert": lambda i: ops.explain(i.run_id, i.key),
        "describe_alert": lambda i: ops.describe(state, i),
        "graph_diff": lambda i: ops.graph_diff(i),
    }


def tools(state: Any) -> list[PackTool]:
    """The nine, in `TOOLS` order."""
    calls = implementations(state)
    return [PackTool(name, model_in, model_out, calls[name], description)
            for name, (model_in, model_out, description) in TOOLS.items()]
