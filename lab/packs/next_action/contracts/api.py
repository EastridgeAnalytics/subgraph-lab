"""The pack's REST routes and MCP tools: paths, inputs, outputs (page 09, "Routes and tools").

They exist only with `LAB_PACKS=fraud,next_action` (decision 57). The push follows the lab's rules with the pack's own code: an
agent's `next_action_apply_push` asks and a person confirms through the pack's push route, unless `LAB_PERSON_CONFIRMS` is off
(decision 54). The lab's own `apply_push` cannot carry a pack run: it loads a lab run and pushes the payments shapes.

Beside the six routes the tools share, five read-only routes serve the app's Next action screen with the shapes of
`app/src/api/types.ts` (`NextActionRunsList`, `NaMapPoints`, `NaMapTree`, `NaConversations`, `NaConversationDetail`),
from the run's stores and artifacts, never from the master graph. They have no tool of their own.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool, model_validator

from lab.contracts.api import PushRequest, PushResult
from lab.contracts.manifest import PushEntity, StepStatus
from lab.packs.next_action.contracts.manifest import NextActionManifest, NextActionRunSpec
from lab.packs.next_action.contracts.sim import AgentView


class NextActionRunIn(BaseModel):
    spec: NextActionRunSpec = Field(default_factory=NextActionRunSpec)


class NextActionRunOut(BaseModel):
    run_id: str
    status: Literal["queued", "done"] = "queued"


class NextActionStatusIn(BaseModel):
    run_id: str
    wait_seconds: int = Field(0, ge=0, le=240)


class NextActionRunIdIn(BaseModel):
    run_id: str


class NextActionMapIn(BaseModel):
    run_id: str | None = None  # None: the newest pack run whose map step is done


class ClusterRow(BaseModel):
    cluster_key: str
    label: int
    size: int
    defeat_rate: float
    mean_quality: float
    top_issue: str
    top_detected: str
    x: float
    y: float
    summary: str


class NextActionMapOut(BaseModel):
    run_id: str
    conversations: int
    clustered: int
    noise: int  # conversations HDBSCAN left out of every cluster
    clusters: list[ClusterRow]
    params: dict[str, float | int | str]  # embedding dim, UMAP and HDBSCAN settings the run used


class NextActionRecommendIn(BaseModel):
    """Recommend for a live view, or for a logged decision point (a conversation and the step before which to decide)."""

    run_id: str | None = None  # None: the newest pack run whose train step is done
    view: AgentView | None = None
    conversation_id: str | None = None
    step: int | None = Field(None, ge=0)
    k: int | None = Field(None, ge=1, le=12)  # None: LAB_NEXT_ACTION_TOP_K

    @model_validator(mode="after")
    def _one_subject(self) -> NextActionRecommendIn:
        if (self.view is None) == (self.conversation_id is None):
            raise ValueError("give a view, or a conversation_id (and a step), not both")
        return self


class Recommendation(BaseModel):
    action_id: str
    name: str
    score: float
    rank: int


class NextActionRecommendOut(BaseModel):
    run_id: str
    model_hash: str
    conversation_id: str
    step: int
    allowed: list[str]
    recommendations: list[Recommendation]  # best first, only allowed actions
    logged_action: str | None = None  # what the logged agent did at this step, for a logged decision point


class NextActionReview(BaseModel):
    """The pack's dry run: relate's plan, the counts the pack read from the master graph, and the keys it lacks."""

    run_id: str
    plan: list[PushEntity]
    plan_text: str
    staged: dict[str, int]  # conversations, clusters, members, recommendations
    missing_on_master: dict[str, int]  # label -> customer keys in the push store the master graph lacks; any stops a push
    push_requested_at: str | None = None


class NextActionApplyPushIn(BaseModel):
    run_id: str
    confirm: StrictBool = False  # decision 50


# ---- the screen's routes (app/src/api/types.ts, `NextAction*` and `Na*`: the same names and fields) -----------------
NaOutcome = Literal["resolved", "handed_off", "asked_for_person", "abandoned"]
NaSplit = Literal["train", "test", "holdout"]
NaReaction = Literal["helped", "neutral", "unhelpful"]


class NextActionRunSummary(BaseModel):
    run_id: str
    status: StepStatus
    created_at: str
    finished_at: str | None
    steps_done: int  # of the steps the run's spec asks for (the push is never one), done or skipped
    steps_total: int


class NextActionRunsList(BaseModel):
    runs: list[NextActionRunSummary]  # newest first


class NaMapPoint(BaseModel):
    conversation_id: str
    x: float  # map_x
    y: float  # map_y, upward as in Bloom
    cluster: int  # the headline label, -1 for none
    cluster_key: str | None  # the headline tree node's key
    fine_cluster_key: str | None  # the level-2 tree node holding it, if one does
    outcome: NaOutcome
    defeat: bool
    issue: str  # what the customer said, by name
    split: NaSplit
    turns: int
    quality: float  # 0 to 100


class NaMapPoints(BaseModel):
    run_id: str
    points: list[NaMapPoint]


class NaTreeNode(BaseModel):
    cluster_key: str
    parent_key: str | None
    level: Literal[0, 1, 2]
    size: int
    headline: bool
    label: int | None  # the headline label on level 1, else null
    name: str  # "All", "Cluster 3", "Cluster 3.2", "Noise cluster 1" (lab.mapping.tree.node_names)
    defeat_rate: float  # 0 to 1
    mean_quality: float  # 0 to 100
    top_issue: str
    summary: str
    x: float
    y: float


class NaMapTree(BaseModel):
    run_id: str
    nodes: list[NaTreeNode]  # the root, the headline clusters, then the finer ones (map_tree.parquet's order)


class NaConversationRow(BaseModel):
    conversation_id: str
    issue: str
    outcome: str
    defeat: bool
    cluster: int  # the headline label, -1 for none or no map
    replay_outcome: str | None  # null when the run has no replay of it
    replay_defeat: bool | None


class NaConversations(BaseModel):
    run_id: str
    conversations: list[NaConversationRow]


class NaDevice(BaseModel):
    product: str  # the product's model code
    family: str
    firmware: str  # the firmware version


class NaRecommendation(BaseModel):
    action_id: str
    name: str
    score: float
    rank: int


class NaLoggedTurn(BaseModel):
    index: int
    turn_id: str
    action_id: str
    action_name: str
    reaction: NaReaction
    recommendations: list[NaRecommendation]  # the model's top three before this turn; none for a training conversation


class NaReplayStep(BaseModel):
    index: int
    action_id: str
    action_name: str
    reaction: str


class NaReplay(BaseModel):
    outcome: str
    defeat: bool
    quality: float
    steps: list[NaReplayStep]


class NaConversationDetail(BaseModel):
    conversation_id: str
    issue_reported: str
    issue_detected: str
    device: NaDevice | None
    split: str
    outcome: str
    defeat: bool
    quality: float
    logged: list[NaLoggedTurn]
    logged_path: str  # the logged actions by name, joined with " > "
    replay: NaReplay | None  # null when the run has no replay of it (no answer key, or a training conversation)
    replay_path: str | None


class NaSliceRequest(BaseModel):
    mode: Literal["schema", "cypher", "search"] = "schema"
    labels: list[str] = Field(default_factory=list)
    family: str | None = None
    outcome: Literal["all", "defeat", "resolved"] | None = None
    since: str | None = None
    until: str | None = None
    query: str | None = None
    text: str | None = None
    k: int | None = 50
    hops: int | None = 1


class NaSliceHit(BaseModel):
    conversation_id: str
    issue: str = ""
    device: str = ""
    outcome: str = ""
    rrf: float | None = None
    found_by: list[str] = Field(default_factory=list)


class NaSliceEstimate(BaseModel):
    mode: Literal["schema", "cypher", "search"]
    conversations: int
    nodes: int
    relationships: int
    memory_bytes: int
    over_cap: bool
    cap: int
    hops: int | None = None
    hits: list[NaSliceHit] = Field(default_factory=list)
    note: str | None = None


# method, path, request model, response model
NEXT_ACTION_ROUTES: list[tuple[str, str, str | None, str]] = [
    ("POST", "/api/next-action/runs", "NextActionRunIn", "NextActionRunOut"),
    ("GET", "/api/next-action/runs/{run_id}", None, "NextActionManifest"),
    ("GET", "/api/next-action/runs/{run_id}/map", None, "NextActionMapOut"),
    ("POST", "/api/next-action/recommend", "NextActionRecommendIn", "NextActionRecommendOut"),
    ("GET", "/api/next-action/runs/{run_id}/review", None, "NextActionReview"),
    ("POST", "/api/next-action/runs/{run_id}/push", "PushRequest", "PushResult"),
    # the screen's (app/src/screens/NextAction.tsx), read from the run's stores and artifacts, never the master graph
    ("POST", "/api/next-action/slice/estimate", "NaSliceRequest", "NaSliceEstimate"),
    ("GET", "/api/next-action/runs", None, "NextActionRunsList"),
    ("GET", "/api/next-action/runs/{run_id}/map/points", None, "NaMapPoints"),
    ("GET", "/api/next-action/runs/{run_id}/map/tree", None, "NaMapTree"),
    ("GET", "/api/next-action/runs/{run_id}/conversations", None, "NaConversations"),
    ("GET", "/api/next-action/runs/{run_id}/conversations/{conversation_id}", None, "NaConversationDetail"),
]

NEXT_ACTION_TOOLS: dict[str, tuple[type[BaseModel], type[BaseModel], str]] = {
    "next_action_run": (NextActionRunIn, NextActionRunOut, "Queue a next-best-action run: pull the conversation graph into a new Relate "
                "store, map the conversations, train and score the recommender, stage the results. Answers at once; "
                "poll next_action_status."),
    "next_action_status": (NextActionStatusIn, NextActionManifest, "A next-best-action run's manifest: each step, its counts and note, what "
                   "Relate did at each step, and the evaluation. wait_seconds up to 240 holds the answer until the run "
                   "stops running."),
    "next_action_map": (NextActionMapIn, NextActionMapOut, "The conversation map of a run: its clusters with size, defeat rate, quality, "
                "the issue they share, a short summary and their place on the 2-D map."),
    "next_action_recommend": (NextActionRecommendIn, NextActionRecommendOut, "The next best actions for one decision point: a live agent "
                      "view, or a logged conversation and step. Only actions the view allows."),
    "next_action_preview_push": (NextActionRunIdIn, NextActionReview, "The dry-run plan for a next-best-action run's write-back. Writes "
                         "nothing."),
    "next_action_apply_push": (NextActionApplyPushIn, PushResult, "Ask for a next-best-action run's push. Needs confirm as the JSON "
                       "boolean true and a fresh next_action_preview_push. By default it sends nothing and a person confirms; "
                       "with LAB_PERSON_CONFIRMS off it pushes."),
}

_ = (PushRequest, NextActionManifest)  # route models, listed for schema export
