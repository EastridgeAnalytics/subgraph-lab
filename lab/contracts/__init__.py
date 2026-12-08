"""The core's contracts (page 97, wave 0d): the run manifest, the staged-table check, the core's routes and the tool
inputs every pack's run tools share. Only the director changes them, with a decision on page 08.
`tools/export_schemas.py` writes their JSON schemas to `lab/contracts/schemas/`, and a test fails when the two disagree.
Each pack's own contracts are in its `contracts/` (the fraud example's in `lab.packs.fraud.contracts`).
"""
from lab.contracts.api import ROUTES
from lab.contracts.manifest import STEP_ORDER, Fallback, PushEntity, Route, RunManifest, Step, StepStatus
from lab.contracts.staged import staged_errors

__all__ = [
    "ROUTES", "STEP_ORDER", "Fallback", "PushEntity", "Route", "RunManifest", "Step", "StepStatus", "staged_errors",
]
