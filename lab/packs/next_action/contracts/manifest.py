"""The pack's run: its spec and its manifest (page 09, "One run").

A pack run lives under `LAB_DATA_DIR/next_action/runs/<run_id>/`, beside the lab's runs and never among them, so the payments
screens, `GET /api/runs` and the worker never see it (decision 57). Its folder has the same parts as a lab run
(`lab.common.store.RunPaths`): the run store `relate pull` fills, the push store, the manifest, staged Parquet, artifacts.

`NextActionManifest` is the lab's `RunManifest` with the pack's steps and four more fields. `relate` says, step by step, what
Relate did and by which route, so a step that could not go through Relate says so on the run (decision 64).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from lab.contracts.manifest import RunManifest, Step

NEXT_ACTION_STEP_ORDER = (
    "pull", "frames", "embed", "map", "dataset", "train", "evaluate", "recommend", "stage", "review", "push",
)


class NextActionRunSpec(BaseModel):
    """What one pack run does. `source` "neo4j" pulls with `relate pull`; "frames" builds the run store straight from a
    generator folder (tests and offline work), and the manifest records that route as `frames`, never as `relate`."""

    source: Literal["neo4j", "frames"] = "neo4j"
    frames_dir: str | None = None  # required for "frames"; for "neo4j", the generator folder whose answer key evaluates
    # (unset: LAB_NEXT_ACTION_ANSWERS when that is set)
    map: bool = True  # B: embed, reduce, cluster
    learn: bool = True  # C: train, evaluate, recommend
    vectors: bool = False  # push each conversation's embedding as next_action_embedding


class NextActionManifest(RunManifest):
    pack: Literal["next_action"] = "next_action"
    steps: list[Step] = Field(default_factory=lambda: [Step(name=n) for n in NEXT_ACTION_STEP_ORDER])
    seed_fingerprint: str | None = None  # generator.json's fingerprint of the data the run pulled, when known
    params: dict[str, float | int | str] = Field(default_factory=dict)  # the LAB_NEXT_ACTION_* values the run used
    evaluation: dict[str, float] = Field(default_factory=dict)  # holdout and test metrics, by name
    relate: dict[str, str] = Field(default_factory=dict)  # step -> what Relate did there, or why it did not
