"""The lab's nine MCP tools (page 06): names, inputs, outputs. The two long ones queue work and answer at once
(decision 38); `run_status` follows them.

By default no tool writes to the master graph: `apply_push` with `confirm=true` asks for the push and a person confirms
it (decision 54). With LAB_PERSON_CONFIRMS off, `apply_push` pushes, the only tool that can. `describe_alert` stores a
summary only after the same checks the API's summaries pass.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool

from lab.contracts.api import CommunityDetail, PushResult, Review, SliceEstimate
from lab.contracts.evidence import Evidence, Summary
from lab.contracts.manifest import RunManifest
from lab.contracts.recipe import PullSpec, Recipe, SearchSpec


class EgressIn(BaseModel):
    recipe: Recipe = Field(default_factory=Recipe)
    pull: PullSpec | None = None


class EgressOut(BaseModel):
    """Decision 38: `egress` queues the pull and the first pass and answers at once with `status` queued; the counts
    and the route are on the run's manifest (`run_status`) when the pull is done."""

    run_id: str
    status: Literal["queued", "done"] = "queued"
    nodes: int | None = None
    relationships: int | None = None
    route: Literal["relate", "bolt"] | None = None


class SearchSliceIn(BaseModel):
    run_id: str
    search: SearchSpec


class ScoreIn(BaseModel):
    run_id: str


class ScoreOut(BaseModel):
    """Decision 38: `score` queues the slice, the models and the scoring and answers at once; poll `run_status`."""

    run_id: str
    status: Literal["queued", "done"] = "queued"
    accounts_scored: int | None = None
    alerts: int | None = None
    communities: int | None = None
    manifest: RunManifest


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


class SubjectIn(BaseModel):
    run_id: str
    key: str  # an account key, an alert key, or a community key


class ExplainOut(BaseModel):
    evidence: Evidence
    summary: Summary | None = None


class DescribeIn(BaseModel):
    run_id: str
    key: str
    text: str


class DescribeOut(BaseModel):
    stored: bool
    summary: Summary  # the template when the text failed a check; failed_reason says why


class GraphDiffIn(BaseModel):
    run_a: str
    run_b: str


class GraphDiffOut(BaseModel):
    accounts_both: int
    score_changes: dict[str, int]
    alerts_new: int
    alerts_gone: int
    communities_a: int
    communities_b: int


TOOLS: dict[str, tuple[type[BaseModel], type[BaseModel], str]] = {
    "egress": (EgressIn, EgressOut, "Queue a fresh run: pull a slice from the master graph into a new run store, then "
               "its first pass. Answers at once with the run id; poll run_status until first_pass (or pull) is done."),
    "run_status": (RunStatusIn, RunManifest, "The run's manifest: every step's status, counts and note, and any "
                   "fallback. After egress or score, call it with wait_seconds (up to 240) until the step you asked "
                   "for is done or failed; it answers early when the run stops running."),
    "search_slice": (SearchSliceIn, SliceEstimate, "Hybrid search plus hops in a run store: hits, size, memory."),
    "score": (ScoreIn, ScoreOut, "Queue the models, factors, policy, communities and summaries on a run's slice. "
              "Answers at once; poll run_status until score is done."),
    "preview_push": (RunIn, Review, "The dry-run plan plus the delta. Writes nothing."),
    "apply_push": (ApplyPushIn, PushResult, "Ask for a run's push to the master graph. Needs confirm as the JSON "
                   "boolean true and a preview_push newer than the last thing staged. By default it sends nothing: a "
                   "person confirms the push. With LAB_PERSON_CONFIRMS off it pushes."),
    "explain_alert": (SubjectIn, ExplainOut, "The evidence object for an account, alert or community."),
    "describe_alert": (DescribeIn, DescribeOut, "Store a summary for an alert or community, after the checks."),
    "graph_diff": (GraphDiffIn, GraphDiffOut, "What changed between two runs."),
}

# CommunityDetail is reachable from explain_alert through the REST route; listed so schema export includes it.
_ = CommunityDetail
