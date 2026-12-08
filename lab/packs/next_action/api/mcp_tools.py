"""The pack's MCP tools (page 09, "Routes and tools"), on the same functions as its routes. `lab.packs.mcp_tools` hands
them to the lab's server after its nine, only when `LAB_PACKS` names `next_action`, as `LAB_PACKS=fraud,next_action` does
(decision 57). The director owns this file.
"""
from __future__ import annotations

from typing import Any

from lab.packs import PackTool
from lab.packs.next_action.api import ops
from lab.packs.next_action.contracts.api import NEXT_ACTION_TOOLS


def tools(state: Any) -> list[PackTool]:
    calls = {
        "next_action_run": lambda i: ops.start(state, i),
        "next_action_status": lambda i: ops.status(i.run_id, i.wait_seconds),
        "next_action_map": lambda i: ops.map_out(i),
        "next_action_recommend": lambda i: ops.recommend(i),
        "next_action_preview_push": lambda i: ops.review(i.run_id),
        "next_action_apply_push": lambda i: ops.request_push(i.run_id, i.confirm),  # decision 54: a person confirms
    }
    return [PackTool(name, model_in, model_out, calls[name], description)
            for name, (model_in, model_out, description) in NEXT_ACTION_TOOLS.items()]
