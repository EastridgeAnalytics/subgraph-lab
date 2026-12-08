"""The conversation graph written into a Relate store straight from the generator's frames (page 09, "One run").

`build_store(frames_dir, path)` is how a run with `source: frames` gets its run store, and how tests get one: the same
labels, keys, properties and relationships the loader puts on Neo4j and `relate pull` brings back, without a Neo4j.
The manifest records that route as `frames`, never as `relate` (decision 64). `node_rows` and `rel_rows` are shared with
the Neo4j loader (`sim/loader.py`), so the two graphs cannot drift apart.

The data track owns this file after wave 0.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl

from lab.common.store import open_store
from lab.packs.next_action.contracts.graph import NODES, RELS, NodeSpec, RelSpec
from lab.packs.next_action.sim.writer import read_frames
from lab.roundtrip.indexes import unique_constraint
from lab.roundtrip.loader import load_rows
from lab.roundtrip.queries import ident

KEY_OF: dict[str, str] = {n.label: n.key for n in NODES}


def node_statement(spec: NodeSpec) -> str:
    return f"UNWIND $rows AS r MERGE (n:{ident(spec.label)} {{{ident(spec.key)}: r.key}}) SET n += r.props"


def rel_statement(spec: RelSpec) -> str:
    return (f"UNWIND $rows AS r MATCH (a:{ident(spec.start)} {{{ident(KEY_OF[spec.start])}: r.s}}) "
            f"MATCH (b:{ident(spec.end)} {{{ident(KEY_OF[spec.end])}: r.e}}) MERGE (a)-[:{ident(spec.type)}]->(b)")


def node_rows(frames: dict[str, pl.DataFrame], spec: NodeSpec) -> list[dict]:
    """`{"key", "props"}` per node. A null property is left out, as the lab's stage does."""
    df = frames[spec.frame].select(list(spec.props))
    return [{"key": r[spec.key], "props": {k: v for k, v in r.items() if k != spec.key and v is not None}}
            for r in df.to_dicts()]


def rel_rows(frames: dict[str, pl.DataFrame], spec: RelSpec) -> list[dict]:
    """`{"s", "e"}` per relationship; a row with either end null (a first turn's NEXT, a turn with no article) is none."""
    df = frames[spec.frame].select(pl.col(spec.start_col).alias("s"), pl.col(spec.end_col).alias("e"))
    return df.drop_nulls().unique().sort("s", "e").to_dicts()


def build_store(frames_dir: Path, path: Path) -> dict[str, int]:
    """Write the graph in `frames_dir` into a new Relate store at `path`. Returns nodes and relationships written."""
    if path.exists() and any(path.iterdir()):
        raise FileExistsError(f"{path} is not empty; a run store is written once")
    frames, _ = read_frames(frames_dir)
    conn = open_store(path)
    try:
        for spec in NODES:
            conn.execute(unique_constraint(spec.label, spec.key))
        nodes = sum(load_rows(conn, node_statement(s), node_rows(frames, s)).rows for s in NODES)
        rels = sum(load_rows(conn, rel_statement(s), rel_rows(frames, s)).rows for s in RELS)
    finally:
        conn.close()
    return {"nodes": nodes, "relationships": rels}
