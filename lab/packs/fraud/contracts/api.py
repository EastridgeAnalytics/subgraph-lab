"""The fraud example's REST routes: paths, request and response shapes. Its routes and MCP tools both sit on these.
The core's routes and the shapes every pack shares are in `lab.contracts.api`; the ones this example's routes
answer with are imported here too (`SHARED`), so every model a row below names is an attribute of this module."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from lab.contracts.api import GraphEdge, GraphNode, PushRequest, PushResult, RunStarted, ShowCode
from lab.contracts.manifest import PushEntity
from lab.packs.fraud.contracts.evidence import Evidence, Summary
from lab.packs.fraud.contracts.factors import Factor
from lab.packs.fraud.contracts.graph import Disposition
from lab.packs.fraud.contracts.recipe import PullSpec, Recipe, SearchSpec

SHARED = (PushRequest, PushResult, RunStarted, ShowCode)  # the core's shapes the rows below name

# method, path, request model, response model. With the core's seven rows (`lab.contracts.api.ROUTES`) these are the
# lab's twenty routes; `lab.packs.default_routes` puts these where the app has always listed them.
ROUTES: list[tuple[str, str, str | None, str]] = [
    ("POST", "/api/slice/estimate", "SliceRequest", "SliceEstimate"),
    ("POST", "/api/slice/run", "SliceRequest", "RunStarted"),
    ("GET", "/api/models", None, "ModelsList"),
    ("GET", "/api/models/{name}/source", None, "SourceFile"),
    ("POST", "/api/runs", "RunRequest", "RunStarted"),
    ("GET", "/api/runs/{run_id}/results/accounts", None, "AccountsPage"),
    ("GET", "/api/runs/{run_id}/results/communities", None, "CommunitiesPage"),
    ("GET", "/api/runs/{run_id}/results/community/{key}", None, "CommunityDetail"),
    ("GET", "/api/runs/{run_id}/review", None, "Review"),
    ("POST", "/api/runs/{run_id}/push", "PushRequest", "PushResult"),
    ("POST", "/api/runs/{run_id}/dispositions", "DispositionRequest", "DispositionResult"),
    ("GET", "/api/runs/{run_id}/timeline", None, "Timeline"),
    ("GET", "/api/runs/{run_id}/code", None, "ShowCode"),
]


class SliceRequest(BaseModel):
    """A search estimate reads a run store whose first pass is done (decision 31): `run_id`, or else the newest such
    run. With neither, the estimate says a schema slice must be pulled first."""

    run_id: str | None = None
    recipe: Recipe = Field(default_factory=Recipe)
    pull: PullSpec | None = None  # overrides recipe.pull
    search: SearchSpec | None = None  # overrides recipe.search


class Hit(BaseModel):
    key: str
    rrf: float
    found_by: list[Literal["vector", "fulltext"]]


class SliceEstimate(BaseModel):
    mode: Literal["schema", "cypher", "search"]
    hits: list[Hit] = Field(default_factory=list)
    hops: int | None = None
    nodes: int
    relationships: int
    memory_bytes: int  # from Relate's documented bytes per node and relationship, times the served factor
    over_cap: bool
    cap: int
    note: str | None = None


class RunRequest(BaseModel):
    recipe: Recipe = Field(default_factory=Recipe)


class ModelInfo(BaseModel):
    name: str
    kind: Literal["model", "factor"]
    description: str
    code_path: str
    factor: Factor | None = None


class SourceFile(BaseModel):
    """A factor's Cypher or Python, or a model's example, as text (decision 43). Read only; the lab never writes it."""

    name: str
    path: str  # relative to the lab's root, such as factors/shared_device.cypher or examples/tgn/example.py
    language: Literal["cypher", "python", "yaml"]
    text: str


class ModelsList(BaseModel):
    models: list[ModelInfo]
    factor_version: str
    policy: dict


class AccountRow(BaseModel):
    key: str
    risk_score: float
    risk_score_model: float | None = None
    risk_score_rules: float | None = None
    factors: list[dict]
    community_key: str | None = None
    alert_key: str | None = None
    disposition: Disposition | None = None


class AccountsPage(BaseModel):
    total: int
    rows: list[AccountRow]


class CommunityRow(BaseModel):
    key: str
    size: int
    score: float
    summary: str | None = None
    summary_source: str | None = None
    disposition: Disposition | None = None


class CommunitiesPage(BaseModel):
    total: int
    rows: list[CommunityRow]


class CommunityDetail(BaseModel):
    row: CommunityRow
    score_parts: dict[str, float]
    evidence: Evidence
    summary: Summary | None = None
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    similar: list[CommunityRow]  # "communities like this one"


class Delta(BaseModel):
    new_alerts: int
    new_communities: int
    accounts_scored: int
    score_changes: dict[str, int]  # bucket ("0.0-0.1", ...) -> accounts whose score moved by that much
    missing_remote_keys: int  # accounts in the push store not found on the master graph, from the sample
    sampled: int
    vectors: int
    dispositions: int
    bytes_estimate: int


class Review(BaseModel):
    run_id: str
    plan: list[PushEntity]  # the dry run, parsed
    plan_text: str  # the dry run as relate printed it
    delta: Delta
    push_requested_at: str | None = None  # decision 54: when an agent asked for this push, while it is not done


class DispositionRequest(BaseModel):
    kind: Literal["account", "alert", "community"]
    key: str
    disposition: Disposition
    by: str


class DispositionResult(BaseModel):
    ok: bool
    staged: bool  # true: it will travel with the next push


class TimelinePoint(BaseModel):
    at: str
    accounts: int
    payments: int
    amount: float


class Timeline(BaseModel):
    start: str
    end: str
    as_of: str | None = None
    points: list[TimelinePoint]
