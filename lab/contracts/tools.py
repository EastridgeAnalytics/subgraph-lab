"""The MCP tool inputs any pack's run tools share: a run, a run's status, and the push an agent asks for. Each pack lists
its own tools in its contracts (the fraud example's nine in `lab.packs.fraud.contracts.tools.TOOLS`).

By default no tool writes to the master graph: an `apply_push` with `confirm=true` asks for the push and a person
confirms it (decision 54).
"""
from __future__ import annotations

from pydantic import BaseModel, Field, StrictBool


class RunIn(BaseModel):
    run_id: str


class RunStatusIn(BaseModel):
    """`wait_seconds` above 0 holds the answer until the run stops running or the time is up, so an agent need not
    poll in a tight loop. It stays under an agent's usual tool timeout."""

    run_id: str
    wait_seconds: int = Field(0, ge=0, le=240)


class ApplyPushIn(BaseModel):
    run_id: str
    confirm: StrictBool = False  # decision 50: the JSON boolean true, never a string or a number
