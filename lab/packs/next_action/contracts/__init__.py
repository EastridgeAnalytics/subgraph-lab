"""The next-best-action pack's contracts (page 09). Only the director changes them, with a decision on page 08, as for the
lab's own (page 97). `python -m lab.packs.next_action schemas` writes their JSON schemas to `contracts/schemas/`, and a test fails
when the files and the models disagree.
"""
from lab.packs.next_action.contracts.api import NEXT_ACTION_ROUTES, NEXT_ACTION_TOOLS
from lab.packs.next_action.contracts.frames import FRAME_ORDER, FRAMES, FrameSpec, GeneratorMeta, frame_errors
from lab.packs.next_action.contracts.graph import (
    ACTION_IDS,
    ACTIONS,
    ISSUES,
    NEXT_ACTION_PREFIX,
    NODES,
    PATTERNS,
    RELS,
)
from lab.packs.next_action.contracts.manifest import (
    NEXT_ACTION_STEP_ORDER,
    NextActionManifest,
    NextActionRunSpec,
)
from lab.packs.next_action.contracts.sim import (
    AgentView,
    ConversationRecord,
    Decision,
    Policy,
    Scenario,
    Scorecard,
    ScorecardWeights,
    TurnRecord,
)
from lab.packs.next_action.contracts.staged import NextActionStagedKind

__all__ = [
    "NEXT_ACTION_ROUTES", "NEXT_ACTION_TOOLS", "FRAME_ORDER", "FRAMES", "FrameSpec", "GeneratorMeta", "frame_errors", "ACTION_IDS",
    "ACTIONS", "ISSUES", "NEXT_ACTION_PREFIX", "NODES", "PATTERNS", "RELS", "NEXT_ACTION_STEP_ORDER", "NextActionManifest", "NextActionRunSpec",
    "AgentView", "ConversationRecord", "Decision", "Policy", "Scenario", "Scorecard", "ScorecardWeights", "TurnRecord",
    "NextActionStagedKind",
]
