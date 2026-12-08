"""The conversation graph as a PyTorch Geometric `HeteroData` (page 09, "The graph a model sees").

`to_hetero(graph, conversations)` keeps only the conversations named (and their turns), and every shared node (customers,
assets, products, firmware, issues, actions, articles). The training graph is built from the training conversations only,
so test and holdout conversations never reach it (decision 63). Node features carry only what an agent could see at the
time: never `outcome`, `defeat`, `quality`, `csat`, `split` or anything from the answer key. A conversation's own node
has no features of its own; what it is comes from its edges.

Features are one-hot categories, a constant where there are none, and two things an agent could see: a firmware node's
version as a category (the planted firmware bug is a camera on 2.1.0, which a device lookup shows), and a turn's step. The
data track owns this file and may enrich the features within that rule.

The tensors are built by the core's `lab.gnn.graph.to_hetero` (page 10): this module chooses the nodes, the order (`NODES`,
then `RELS`) and the features; `NextActionHetero` is the core's `HeteroGraph`.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from lab.gnn.graph import HeteroGraph
from lab.packs.next_action.contracts.graph import (
    ACTION,
    ACTION_IDS,
    ARTICLE,
    CONVERSATION,
    CUSTOMER,
    FIRMWARE,
    ISSUE,
    ISSUES,
    NODES,
    PRODUCT,
    RELS,
    TURN,
)
from lab.packs.next_action.graphdata.frames import GraphFrames
from lab.packs.next_action.sim.world import PRODUCTS

if TYPE_CHECKING:
    import torch

FIRMWARE_VERSIONS: tuple[str, ...] = tuple(sorted({v for _f, _c, versions in PRODUCTS for v in versions}))

# label -> (property, its categories) one-hot encoded; a label not listed gets one constant feature
CATEGORICAL: dict[str, tuple[str, tuple[str, ...]]] = {
    CUSTOMER: ("segment", ("home", "small_office")),
    PRODUCT: ("family", ("router", "camera", "doorbell", "hub", "thermostat", "plug")),
    ISSUE: ("issue_id", tuple(ISSUES)),
    ACTION: ("action_id", ACTION_IDS),
    ARTICLE: ("topic", ("restart", "network", "pairing", "setup")),
    TURN: ("reaction", ("helped", "neutral", "unhelpful")),
    FIRMWARE: ("version", FIRMWARE_VERSIONS),
}
STEPS = 12  # a turn's step is `index / STEPS`, one more feature beside its reaction; LAB_NEXT_ACTION_MAX_TURNS is 12
NEVER_FEATURES = frozenset({"outcome", "defeat", "quality", "csat", "split", "handoff_required", "repeat_contact_7d",
                            "turns", "clarifying_questions", "repeated_actions", "ended_at"})


NextActionHetero = HeteroGraph  # `data` (the HeteroData) and `keys` (label -> node keys in index order)


def _features(label: str, df: pl.DataFrame) -> torch.Tensor:
    import torch

    if label in CATEGORICAL:
        prop, cats = CATEGORICAL[label]
        assert prop not in NEVER_FEATURES
        values = df[prop].to_list()
        x = torch.zeros((len(values), len(cats)), dtype=torch.float32)
        for i, v in enumerate(values):
            if v in cats:
                x[i, cats.index(v)] = 1.0
        if label == TURN:  # the step the turn was taken at, which an agent knows
            x = torch.cat([x, (torch.tensor(df["index"].to_list(), dtype=torch.float32) / STEPS).unsqueeze(1)], dim=1)
        return x
    return torch.ones((df.height, 1), dtype=torch.float32)


def to_hetero(graph: GraphFrames, conversations: list[str] | None = None) -> NextActionHetero:
    """The graph as `HeteroData`, restricted to `conversations` (None: all of them). Edge types are
    `(start label, relationship type, end label)` as in `RELS`, directed as stored; add reverse edges with
    `torch_geometric.transforms.ToUndirected` where a model wants them."""
    from lab.gnn.graph import to_hetero as core_to_hetero

    nodes = dict(graph.nodes)
    if conversations is not None:
        keep = sorted(set(conversations))
        nodes[CONVERSATION] = nodes[CONVERSATION].filter(pl.col("conversation_id").is_in(keep))
        turns_of = graph.rels["HAS_TURN"].filter(pl.col("start").is_in(keep))["end"].to_list()
        nodes[TURN] = nodes[TURN].filter(pl.col("turn_id").is_in(turns_of))
    return core_to_hetero({spec.label: nodes[spec.label] for spec in NODES},
                          {(spec.start, spec.type, spec.end): graph.rels[spec.type] for spec in RELS},
                          key_of={spec.label: spec.key for spec in NODES}, features=_features)
