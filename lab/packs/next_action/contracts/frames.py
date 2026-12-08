"""The Parquet frames the generator writes (page 09, "The frames"). This is the boundary between the data track and the
other two: the map and model tracks code against these columns, whatever the simulator inside becomes.

Each frame is one file, `<name>.parquet`, in the generator's output folder, beside `generator.json`. Column order is
the order below, rows are sorted by the key, and the same seed gives byte-identical files (decision 62). Timestamps are
UTC ISO-8601 strings with a Z, never datetimes, so they cross Relate and a push untouched (decision 23).

`graph_safe` says whether a frame's columns may go into the graph a model learns from. The answer key and the scorecard
columns built from it (`right_first_action`, `path_efficiency`, `quality_oracle`) never do (decision 63).
"""
from __future__ import annotations

from typing import Literal

import polars as pl
from pydantic import BaseModel

Dtype = Literal["str", "i64", "f64", "bool", "list[str]"]

_POLARS: dict[str, pl.DataType] = {
    "str": pl.String(), "i64": pl.Int64(), "f64": pl.Float64(), "bool": pl.Boolean(), "list[str]": pl.List(pl.String()),
}


class Column(BaseModel):
    name: str
    dtype: Dtype
    nullable: bool = False


class FrameSpec(BaseModel):
    name: str
    key: str
    columns: tuple[Column, ...]
    graph_safe: bool = True

    @property
    def names(self) -> list[str]:
        return [c.name for c in self.columns]

    def polars_schema(self) -> dict[str, pl.DataType]:
        return {c.name: _POLARS[c.dtype] for c in self.columns}


def _c(name: str, dtype: Dtype = "str", nullable: bool = False) -> Column:
    return Column(name=name, dtype=dtype, nullable=nullable)


FRAMES: dict[str, FrameSpec] = {f.name: f for f in (
    FrameSpec(name="customers", key="customer_id", columns=(_c("customer_id"), _c("segment"), _c("since"))),
    FrameSpec(name="products", key="product_id", columns=(_c("product_id"), _c("family"), _c("model_code"))),
    FrameSpec(name="firmware", key="firmware_id", columns=(
        _c("firmware_id"), _c("product_id"), _c("version"), _c("released_at"))),
    FrameSpec(name="assets", key="asset_id", columns=(
        _c("asset_id"), _c("customer_id"), _c("product_id"), _c("firmware_id"), _c("serial"), _c("registered_at"))),
    FrameSpec(name="issues", key="issue_id", columns=(_c("issue_id"), _c("name"))),
    FrameSpec(name="actions", key="action_id", columns=(
        _c("action_id"), _c("name"), _c("kind"), _c("needs_lookup", "bool"), _c("ends_conversation", "bool"))),
    FrameSpec(name="articles", key="article_id", columns=(
        _c("article_id"), _c("topic"), _c("family", nullable=True), _c("title"))),
    FrameSpec(name="conversations", key="conversation_id", columns=(
        _c("conversation_id"), _c("customer_id"), _c("asset_id"), _c("stated_issue"), _c("detected_issue"),
        _c("started_at"), _c("ended_at"), _c("outcome"), _c("handoff_required", "bool"), _c("defeat", "bool"),
        _c("turns", "i64"), _c("clarifying_questions", "i64"), _c("repeated_actions", "i64"), _c("quality", "f64"),
        _c("csat", "i64", nullable=True), _c("repeat_contact_7d", "bool"), _c("split"), _c("policy"))),
    FrameSpec(name="turns", key="turn_id", columns=(
        _c("turn_id"), _c("conversation_id"), _c("index", "i64"), _c("prev_turn_id", nullable=True), _c("action_id"),
        _c("article_id", nullable=True), _c("reaction"), _c("at"), _c("propensity", "f64"), _c("explored", "bool"))),
    FrameSpec(name="answer_key", key="conversation_id", graph_safe=False, columns=(
        _c("conversation_id"), _c("true_cause"), _c("pattern"), _c("best_path", "list[str]"), _c("best_path_len", "i64"),
        _c("patience", "i64"), _c("detected_correct", "bool"), _c("seed", "i64"))),
    FrameSpec(name="scorecard", key="conversation_id", graph_safe=False, columns=(
        _c("conversation_id"), _c("policy"), _c("outcome"), _c("defeat", "bool"), _c("handoff_required", "bool"),
        _c("turns", "i64"), _c("clarifying_questions", "i64"), _c("repeated_actions", "i64"),
        _c("right_first_action", "bool"), _c("path_efficiency", "f64"), _c("quality", "f64"),
        _c("quality_oracle", "f64"), _c("csat", "i64", nullable=True), _c("repeat_contact_7d", "bool"))),
    FrameSpec(name="splits", key="conversation_id", columns=(
        _c("conversation_id"), _c("split"), _c("holdout_name", nullable=True), _c("time_rank", "i64"))),
)}

FRAME_ORDER: tuple[str, ...] = tuple(FRAMES)
META_FILE = "generator.json"


class GeneratorMeta(BaseModel):
    """`generator.json`: what made the frames. `fingerprint` is the SHA-256 of the frames' bytes in `FRAME_ORDER`, the
    seed's identity for the loader's guard (decision 59)."""

    pack: Literal["next_action"] = "next_action"
    version: str
    simulator: str  # "stub" until the data track replaces it
    seed: int
    size: str
    counts: dict[str, int]
    fingerprint: str


def frame_errors(name: str, df: pl.DataFrame) -> list[str]:
    """Every way `df` breaks the frame contract `name`. Empty means it is valid.

    The columns are exactly the contract's, in its order, with its types; the key is unique and never null; a column
    that is not nullable has no nulls.
    """
    spec = FRAMES.get(name)
    if spec is None:
        return [f"no frame contract named {name!r}; known: {sorted(FRAMES)}"]
    errors: list[str] = []
    if df.columns != spec.names:
        errors.append(f"{name}: columns are {df.columns}, the contract says {spec.names}")
        return errors
    want = spec.polars_schema()
    for col in spec.columns:
        got = df.schema[col.name]
        if got != want[col.name] and not (got == pl.Null and col.nullable):
            errors.append(f"{name}.{col.name}: type {got}, the contract says {col.dtype}")
        elif not col.nullable and df[col.name].null_count():
            errors.append(f"{name}.{col.name}: {df[col.name].null_count()} nulls in a column that is not nullable")
    key = df[spec.key]
    if key.null_count():
        errors.append(f"{name}: key {spec.key!r} has nulls")
    if key.n_unique() != df.height:
        errors.append(f"{name}: key {spec.key!r} has {df.height - key.n_unique()} duplicates")
    return errors


def empty_frame(name: str) -> pl.DataFrame:
    """A frame with the contract's columns and types and no rows."""
    return pl.DataFrame(schema=FRAMES[name].polars_schema())
