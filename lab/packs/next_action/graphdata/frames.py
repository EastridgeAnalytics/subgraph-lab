"""The conversation graph read from a run's Relate store into Polars frames, through Arrow (page 09, "Reading from Relate").

`read_graph(conn)` is how the map and model tracks see the graph: one frame per label (its key and properties) and one
per relationship type (its two end keys), read with Cypher from the store `relate pull` filled. Nothing here reads the
generator's Parquet: the run reads what Relate holds (decision 64).

The data track owns this file after wave 0.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from lab.common.arrow import query_frame
from lab.packs.next_action.contracts.graph import NODES, RELS
from lab.roundtrip.queries import ident


@dataclass
class GraphFrames:
    """`nodes[label]` has the key column first, then the properties in `NODES` order; `rels[type]` has `start`, `end`."""

    nodes: dict[str, pl.DataFrame]
    rels: dict[str, pl.DataFrame]

    def counts(self) -> dict[str, int]:
        return {**{k: v.height for k, v in self.nodes.items()}, **{k: v.height for k, v in self.rels.items()}}


def read_graph(conn) -> GraphFrames:
    """Every label and relationship type in `NODES` and `RELS`, from the Relate connection `conn`, sorted by key."""
    nodes = {}
    for spec in NODES:
        cols = ", ".join(f"n.{ident(p)} AS {ident(p)}" for p in spec.props)
        nodes[spec.label] = query_frame(conn, f"MATCH (n:{ident(spec.label)}) RETURN {cols} ORDER BY n.{ident(spec.key)}")
    key = {n.label: n.key for n in NODES}
    rels = {}
    for spec in RELS:
        q = (f"MATCH (a:{ident(spec.start)})-[:{ident(spec.type)}]->(b:{ident(spec.end)}) "
             f"RETURN a.{ident(key[spec.start])} AS start, b.{ident(key[spec.end])} AS end ORDER BY start, end")
        rels[spec.type] = query_frame(conn, q)
    return GraphFrames(nodes=nodes, rels=rels)
