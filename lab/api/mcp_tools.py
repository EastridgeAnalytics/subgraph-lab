"""The lab's MCP server (page 06): every pack's tools, on the same functions as its REST routes (`lab.packs.mcp_tools`).

Each pack's contracts name its tools, with each one's input and output model (the fraud example's nine in
`lab.packs.fraud.contracts.tools.TOOLS`). Each tool takes its input model's fields as its arguments (an agent sends
`{"run_id": ..., "confirm": true}`, not a wrapper) and returns its output model, so the schemas an agent reads are the
contract's.

`apply_push` refuses unless `confirm` is true (A5), before anything is opened. Then, by default, it asks for the push and
sends nothing: a person confirms it (decision 54, `lab.api.ops.request_push`). A failure an agent should read comes back
as a tool error with one plain sentence; the same sentence a route would put in `{"detail": ...}`.

A field's constraints go into the tool's signature with its type (decision 50). The SDK checks a call's arguments
against a model of its own, built from that signature, before the contract's model sees them. With the type alone it
would read `"yes"` or `1` as `confirm` true.
"""
from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel

from lab.api import ops
from lab.api.errors import as_api_error
from lab.packs import instructions as pack_instructions
from lab.packs import mcp_tools as pack_tools


def _tool(name: str, model_in: type[BaseModel], model_out: type[BaseModel], call: Callable[[Any], BaseModel],
          description: str) -> Callable[..., BaseModel]:
    """A function whose signature is the input model's fields and whose return type is the output model: what the SDK
    turns into the tool's input and output schemas."""

    def tool(**kwargs: Any) -> BaseModel:
        try:
            return call(model_in(**kwargs))
        except Exception as e:  # noqa: BLE001 (every failure becomes the sentence an agent can read)
            raise ToolError(as_api_error(e).detail) from e

    params = [
        inspect.Parameter(
            field, inspect.Parameter.KEYWORD_ONLY,
            annotation=Annotated[(info.annotation, *info.metadata)] if info.metadata else info.annotation,
            default=inspect.Parameter.empty if info.is_required() else info.get_default(call_default_factory=True),
        )
        for field, info in model_in.model_fields.items()
    ]
    tool.__signature__ = inspect.Signature(params, return_annotation=model_out)  # type: ignore[attr-defined]
    tool.__name__, tool.__doc__ = name, description
    return tool


def build_mcp(state: ops.LabState) -> MCPServer:
    """The tools of every pack `LAB_PACKS` turns on, on one MCP server, ready to be served over streamable HTTP: the
    default pack's first (the fraud example's nine, by default), then each other pack's (decision 57). The default pack's
    instructions are the server's."""
    server = MCPServer("subgraph-lab", instructions=pack_instructions())
    for name, model_in, model_out, call, description in pack_tools(state):
        server.add_tool(_tool(name, model_in, model_out, call, description), name=name, description=description)
    return server
