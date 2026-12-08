"""The core's REST routes: paths, request and response shapes, and the shapes any pack's routes share (a push, a graph to
draw, show-code). Each pack's own routes are in its contracts (the fraud example's in
`lab.packs.fraud.contracts.api.ROUTES`)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, StrictBool

from lab.contracts.manifest import PushEntity, RunManifest

# method, path, request model, response model
ROUTES: list[tuple[str, str, str | None, str]] = [
    ("GET", "/api/health", None, "Health"),
    ("POST", "/api/connect/test", "ConnectTest", "ConnectResult"),
    ("POST", "/api/connect/use", "ConnectTest", "ConnectResult"),
    ("GET", "/api/connect", None, "ConnectResult"),
    ("GET", "/api/runs", None, "RunsList"),
    ("GET", "/api/runs/{run_id}", None, "RunManifest"),
    ("POST", "/api/runs/{run_id}/resume", None, "RunStarted"),
]


class Health(BaseModel):
    ok: bool
    version: str
    relate: str


class ConnectTest(BaseModel):
    uri: str | None = None  # None means the settings
    username: str | None = None
    password: str | None = None
    database: str | None = None


class ConnectResult(BaseModel):
    ok: bool
    neo4j_version: str | None = None
    edition: str | None = None
    query_uri: str | None = None
    pull_route: Literal["relate", "bolt"] | None = None
    message: str


class RunStarted(BaseModel):
    run_id: str


class RunsList(BaseModel):
    runs: list[RunManifest]


class GraphNode(BaseModel):
    id: str
    label: str
    props: dict = Field(default_factory=dict)


class GraphEdge(BaseModel):
    source: str
    target: str
    type: str
    props: dict = Field(default_factory=dict)


class PushRequest(BaseModel):
    confirm: StrictBool = False  # decision 50: the JSON boolean true, never a string or a number


class PushResult(BaseModel):
    run_id: str
    pushed: bool
    entities: list[PushEntity]
    resumed: bool = False
    waiting_for_person: bool = False  # decision 54: apply_push asked for the push, sent nothing; a person confirms
    message: str


class ShowCode(BaseModel):
    recipe_yaml: str
    python: str
