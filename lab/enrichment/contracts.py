"""Pydantic contracts for General Enrichment: schema discovery, slice estimation, GDS run config, results, and review."""
from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from lab.contracts.api import GraphEdge, GraphNode
from lab.contracts.manifest import PushEntity, RunManifest, Step, StepStatus

AlgorithmId = Literal["pagerank", "louvain", "betweenness", "wcc", "degree", "triangles", "node2vec"]
SliceMode = Literal["cypher", "search"]

ALL_ALGORITHMS: tuple[AlgorithmId, ...] = (
    "pagerank",
    "louvain",
    "betweenness",
    "wcc",
    "degree",
    "triangles",
    "node2vec",
)

ALGORITHM_INFO: tuple[dict[str, Any], ...] = (
    {
        "id": "pagerank",
        "name": "PageRank",
        "group": "centrality",
        "properties": ["pagerank"],
        "description": "Influence score of each node from incoming and outgoing links.",
    },
    {
        "id": "louvain",
        "name": "Louvain communities",
        "group": "community",
        "properties": ["community"],
        "description": "Modularity-based community ID for each node (largest first).",
    },
    {
        "id": "betweenness",
        "name": "Betweenness centrality",
        "group": "centrality",
        "properties": ["betweenness"],
        "description": "How often a node bridges shortest paths between other nodes.",
    },
    {
        "id": "wcc",
        "name": "Weakly connected components",
        "group": "community",
        "properties": ["component"],
        "description": "Connected island ID (largest component is 0).",
    },
    {
        "id": "degree",
        "name": "Degree centrality",
        "group": "centrality",
        "properties": ["degree", "degree_centrality"],
        "description": "Connection count and normalized degree centrality.",
    },
    {
        "id": "triangles",
        "name": "Triangle count & clustering",
        "group": "community",
        "properties": ["triangles", "clustering"],
        "description": "Closed triangles and local clustering coefficient.",
    },
    {
        "id": "node2vec",
        "name": "Node2Vec embeddings",
        "group": "embedding",
        "properties": ["embedding"],
        "description": "Structural vector embedding written as a float list property.",
    },
)

PREFIX_RE = re.compile(r"^[a-z][a-z0-9_]{0,20}_$")
WEIGHT_PROP_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,40}$")
ENRICH_STEPS = ("pull", "enrich", "stage", "review", "push")


def check_prefix(value: str) -> str:
    v = value.strip()
    if not v.endswith("_"):
        v = f"{v}_"
    if not PREFIX_RE.match(v):
        raise ValueError("property prefix must start with a lowercase letter, use only lowercase letters/digits/underscores, and end with '_'")
    return v


def check_weight_property(value: str | None) -> str | None:
    if value is None:
        return None
    v = value.strip()
    if not v:
        return None
    if not WEIGHT_PROP_RE.match(v):
        raise ValueError("weight property must start with a letter and use only letters, digits, and underscores")
    return v


class EnrichPreset(BaseModel):
    id: str
    title: str
    mode: SliceMode
    description: str
    query: str | None = None
    text: str | None = None
    search_label: str | None = None
    k: int = 40
    hops: int = 1


class EnrichIndexInfo(BaseModel):
    name: str
    type: str
    labels: list[str] = Field(default_factory=list)
    properties: list[str] = Field(default_factory=list)


class EnrichSchemaInfo(BaseModel):
    labels: list[str] = Field(default_factory=list)
    relationship_types: list[str] = Field(default_factory=list)
    label_keys: dict[str, str] = Field(default_factory=dict)
    weight_property_candidates: list[str] = Field(default_factory=list)
    vector_indexes: list[EnrichIndexInfo] = Field(default_factory=list)
    fulltext_indexes: list[EnrichIndexInfo] = Field(default_factory=list)
    presets: list[EnrichPreset] = Field(default_factory=list)
    algorithms: list[dict[str, Any]] = Field(default_factory=lambda: list(ALGORITHM_INFO))


class EnrichSliceRequest(BaseModel):
    mode: SliceMode = "cypher"
    query: str | None = None
    text: str | None = None
    search_label: str | None = None
    k: int = Field(default=40, ge=1, le=500)
    hops: int = Field(default=1, ge=0, le=3)


class EnrichSampleNode(BaseModel):
    label: str
    key_prop: str | None = None
    key_value: str | int | None = None
    preview: str = ""
    score: float | None = None
    found_by: list[str] = Field(default_factory=list)


class EnrichLabelCount(BaseModel):
    label: str
    count: int
    key_prop: str | None = None
    writable: bool = False


class EnrichSliceEstimate(BaseModel):
    mode: SliceMode
    nodes: int
    relationships: int
    memory_bytes: int
    over_cap: bool
    cap: int
    hops: int | None = None
    labels: list[EnrichLabelCount] = Field(default_factory=list)
    keyed_labels: dict[str, str] = Field(default_factory=dict)
    unkeyed_labels: list[str] = Field(default_factory=list)
    weight_property_candidates: list[str] = Field(default_factory=list)
    sample_nodes: list[EnrichSampleNode] = Field(default_factory=list)
    note: str | None = None


class EnrichRunRequest(BaseModel):
    slice: EnrichSliceRequest
    algorithms: list[AlgorithmId] = Field(default_factory=lambda: ["pagerank", "louvain", "betweenness", "wcc", "degree", "triangles", "node2vec"])
    prefix: str = "gds_"
    weight_property: str | None = None
    target_labels: list[str] = Field(default_factory=list)
    embedding_dim: int = Field(default=32, ge=8, le=128)

    @field_validator("prefix")
    @classmethod
    def _valid_prefix(cls, v: str) -> str:
        return check_prefix(v)

    @field_validator("weight_property")
    @classmethod
    def _valid_weight_property(cls, v: str | None) -> str | None:
        return check_weight_property(v)

    @field_validator("algorithms")
    @classmethod
    def _non_empty_algos(cls, v: list[AlgorithmId]) -> list[AlgorithmId]:
        unique = list(dict.fromkeys(v))
        if not unique:
            raise ValueError("select at least one enrichment algorithm")
        return unique


class EnrichRunStarted(BaseModel):
    run_id: str
    status: StepStatus = StepStatus.RUNNING


class EnrichRunSummary(BaseModel):
    run_id: str
    status: StepStatus
    created_at: str
    finished_at: str | None = None
    mode: SliceMode = "cypher"
    algorithms: list[str] = Field(default_factory=list)
    prefix: str = "gds_"
    weight_property: str | None = None
    nodes: int = 0
    relationships: int = 0
    pushed: bool = False


class EnrichRunsList(BaseModel):
    runs: list[EnrichRunSummary] = Field(default_factory=list)


class EnrichManifest(RunManifest):
    """Run manifest for General Enrichment, compatible with `lab.writeback`."""

    pack: str = "enrichment"
    prefix: str = "gds_"
    mode: SliceMode = "cypher"
    algorithms: list[str] = Field(default_factory=list)
    weight_property: str | None = None
    label_keys: dict[str, str] = Field(default_factory=dict)
    steps: list[Step] = Field(default_factory=lambda: [Step(name=n) for n in ENRICH_STEPS])


class EnrichNodeRow(BaseModel):
    node_id: str
    label: str
    key_prop: str
    key_value: str | int
    props_preview: str = ""
    pagerank: float | None = None
    community: int | None = None
    betweenness: float | None = None
    component: int | None = None
    degree: int | None = None
    degree_centrality: float | None = None
    triangles: int | None = None
    clustering: float | None = None
    embedding_dim: int | None = None
    embedding_preview: str | None = None


class EnrichCommunitySummary(BaseModel):
    community: int
    size: int
    top_label: str
    mean_pagerank: float | None = None
    top_node: str


class EnrichResults(BaseModel):
    run_id: str
    prefix: str
    algorithms: list[str]
    weight_property: str | None = None
    total_nodes: int
    total_relationships: int
    enriched_nodes: int
    communities_count: int | None = None
    components_count: int | None = None
    max_pagerank: float | None = None
    embedding_dim: int | None = None
    label_keys: dict[str, str] = Field(default_factory=dict)
    communities: list[EnrichCommunitySummary] = Field(default_factory=list)
    nodes: list[EnrichNodeRow] = Field(default_factory=list)
    graph_nodes: list[GraphNode] = Field(default_factory=list)
    graph_edges: list[GraphEdge] = Field(default_factory=list)


class EnrichCheckQuery(BaseModel):
    name: str
    description: str
    cypher: str


class EnrichReview(BaseModel):
    run_id: str
    prefix: str
    algorithms: list[str]
    weight_property: str | None = None
    label_keys: dict[str, str] = Field(default_factory=dict)
    plan: list[PushEntity]
    plan_text: str
    staged: dict[str, int]
    missing_on_master: dict[str, int] = Field(default_factory=dict)
    conflicts: dict[str, int] = Field(default_factory=dict)
    constraints_to_create: list[str] = Field(default_factory=list)
    push_requested_at: str | None = None
    check_queries: list[EnrichCheckQuery] = Field(default_factory=list)
