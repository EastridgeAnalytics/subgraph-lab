"""One vector per conversation from its subgraph (page 09, "The map", step 2).

Page 09: "A conversation's vector pools its own subgraph: the mean of its turns' vectors, the mean of the actions it took
(each turn counted), its detected issue, its asset, product and firmware, concatenated with its own node's vector. It
never uses outcome, defeat, quality or the survey: the clusters must find the failures, not be told them."

The map track owns this file.

What the vector is made of is a `PoolRecipe`: named blocks, each scaled to an L2 norm equal to its weight, concatenated
in `BLOCKS` order. A block with weight 0 is left out and takes no width. Two families:

- learned: Node2Vec vectors (`LAB_NEXT_ACTION_EMBEDDING_DIM` wide) pooled over the conversation's own subgraph. Node2Vec reads
  the edges only, so no node property, outcome included, can reach them.
- structural: counts read from the conversation's own subgraph, the things a help agent could see: which actions in
  which order, the detected and the stated issue, whether they differ, the number of turns, and the device's family and
  firmware (from the conversation's own asset, or only once the agent has looked it up: `device_gate`).

Read from the graph, never: `outcome`, `defeat`, `quality`, `csat`, `split`, `handoff_required`, `repeat_contact_7d`,
the `turns`, `clarifying_questions` and `repeated_actions` counts (recomputed from the turns instead), a turn's
`reaction`, and anything of the generator's answer key.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import polars as pl

from lab.packs.next_action.contracts.graph import (
    ACTION,
    ACTION_IDS,
    ASSET,
    CONVERSATION,
    FIRMWARE,
    ISSUE,
    ISSUES,
    PRODUCT,
    TURN,
)

if TYPE_CHECKING:
    import numpy as np

    from lab.packs.next_action.graphdata.frames import GraphFrames
    from lab.packs.next_action.graphdata.hetero import NextActionHetero

LOOKUP = "look_up_device"
FAMILIES = ("router", "camera", "doorbell", "hub", "thermostat", "plug")
POSITIONS = 4  # the first four actions are told apart by position
BLOCKS = (
    "n2v_turns", "n2v_actions", "n2v_detected", "n2v_device", "n2v_own",
    "s_actions", "s_order", "s_detected", "s_stated", "s_mismatch", "s_turns", "s_family", "s_firmware",
)


@dataclass(frozen=True)
class PoolRecipe:
    """Block weights. Every block is scaled to an L2 norm of its weight, so a weight is its share of the distance.

    `drop_closing`: leave out the closing turn, the one whose action ends the conversation (confirm resolved, hand off,
    start a replacement). Those actions are the conversation's outcome in the agent's own words, so a vector that holds
    them is told the answer. `device_gate`: the device's family and firmware count only when the agent has looked the
    device up (what it could see); off, they come from the conversation's own asset (what the log holds)."""

    weights: dict[str, float] = field(default_factory=dict)
    drop_closing: bool = True
    device_gate: bool = False

    def active(self) -> list[str]:
        return [b for b in BLOCKS if self.weights.get(b, 0.0) > 0]

    def describe(self) -> str:
        parts = ", ".join(f"{b}={self.weights[b]:g}" for b in self.active())
        return f"{parts}; closing turn {'dropped' if self.drop_closing else 'kept'}; device " + (
            "once looked up" if self.device_gate else "from the asset")


# What the map uses (chosen by `tools/next_action_map_report.py --compare` on the stub's default frames; the attempts are in the
# tool's RECIPES and in the track's report): the learned half is the mean of the vectors of the actions the conversation took
# (Node2Vec, `LAB_NEXT_ACTION_EMBEDDING_DIM` wide), the structural half is the order of the first four actions, the detected and the
# stated issue (twice the weight: they say what the conversation is about), whether the two differ, and the device's
# family and firmware. The turn count and the action counts are left out: they split a failing path into pieces.
DEFAULT_RECIPE = PoolRecipe(weights={
    "n2v_actions": 0.5, "s_order": 1.0, "s_detected": 2.0, "s_stated": 2.0, "s_mismatch": 1.0, "s_family": 1.0,
    "s_firmware": 1.0,
})


def _unit(v: np.ndarray) -> np.ndarray:
    import numpy as np

    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def without_closing_turns(graph: GraphFrames) -> GraphFrames:
    """The graph without the turns whose action ends the conversation, and their edges. The conversations stay."""
    from lab.packs.next_action.graphdata.frames import GraphFrames as Frames

    actions = graph.nodes[ACTION]
    closing = set(actions.filter(pl.col("ends_conversation"))["action_id"])
    gone = {t for t, a in graph.rels["TOOK"].iter_rows() if a in closing}
    nodes = dict(graph.nodes)
    nodes[TURN] = nodes[TURN].filter(~pl.col("turn_id").is_in(gone))
    rels = dict(graph.rels)
    rels["HAS_TURN"] = rels["HAS_TURN"].filter(~pl.col("end").is_in(gone))
    rels["NEXT"] = rels["NEXT"].filter(~pl.col("start").is_in(gone) & ~pl.col("end").is_in(gone))
    rels["TOOK"] = rels["TOOK"].filter(~pl.col("start").is_in(gone))
    rels["OFFERED"] = rels["OFFERED"].filter(~pl.col("start").is_in(gone))
    return Frames(nodes=nodes, rels=rels)


class _Subgraphs:
    """Each conversation's own subgraph, read once: its action sequence, its issues, its device."""

    def __init__(self, graph: GraphFrames):
        index = dict(zip(graph.nodes[TURN]["turn_id"], graph.nodes[TURN]["index"], strict=True))
        turn_conv = {t: c for c, t in graph.rels["HAS_TURN"].iter_rows()}
        took = dict(graph.rels["TOOK"].iter_rows())
        by_conv: dict[str, list[tuple[int, str, str]]] = {}
        for turn, action in took.items():
            conv = turn_conv.get(turn)
            if conv is not None:
                by_conv.setdefault(conv, []).append((index[turn], turn, action))
        self.turns = {c: [(t, a) for _, t, a in sorted(rows)] for c, rows in by_conv.items()}
        self.detected = dict(graph.rels["DETECTED_AS"].iter_rows())
        self.stated = dict(graph.rels["REPORTED"].iter_rows())
        self.asset = dict(graph.rels["ABOUT_ASSET"].iter_rows())
        self.product = dict(graph.rels["IS_MODEL"].iter_rows())
        self.firmware = dict(graph.rels["RUNS_FIRMWARE"].iter_rows())
        family = graph.nodes[PRODUCT]
        self.family = dict(zip(family["product_id"], family["family"], strict=True))

    def actions(self, conv: str) -> list[str]:
        return [a for _, a in self.turns.get(conv, [])]

    def device(self, conv: str, gate: bool) -> tuple[str, str, str] | None:
        """(asset, product, firmware) of the conversation's asset; with `gate`, only once the agent has looked it up."""
        if conv not in self.asset or (gate and LOOKUP not in self.actions(conv)):
            return None
        asset = self.asset[conv]
        return asset, self.product.get(asset, ""), self.firmware.get(asset, "")


def conversation_vectors(graph: GraphFrames, hetero: NextActionHetero, node_vecs: dict[str, np.ndarray],
                         recipe: PoolRecipe | None = None) -> tuple[list[str], np.ndarray]:
    """(conversation ids sorted, an array [conversations, width]). The width is the sum of the active blocks' widths:
    `block_widths(recipe, dim)`. The ids are every conversation in `hetero`, in sorted order."""
    import numpy as np

    recipe = recipe or DEFAULT_RECIPE
    sub = _Subgraphs(without_closing_turns(graph) if recipe.drop_closing else graph)
    ids = sorted(hetero.keys[CONVERSATION])
    firmware_ids = list(graph.nodes[FIRMWARE]["firmware_id"])
    issue_ids = list(ISSUES)
    idx = {label: hetero.index(label) for label in hetero.keys}
    dim = next(iter(node_vecs.values())).shape[1]
    zero = np.zeros(dim)

    def vec(label: str, key: str | None) -> np.ndarray:
        return node_vecs[label][idx[label][key]] if key in idx[label] else zero

    def onehot(value: str | None, options: list[str]) -> np.ndarray:
        out = np.zeros(len(options))
        if value in options:
            out[options.index(value)] = 1.0
        return out

    blocks: dict[str, list[np.ndarray]] = {b: [] for b in recipe.active()}
    for conv in ids:
        turns, actions = sub.turns.get(conv, []), sub.actions(conv)
        dev = sub.device(conv, recipe.device_gate)
        row: dict[str, np.ndarray] = {}
        if "n2v_turns" in blocks:
            row["n2v_turns"] = np.mean([vec(TURN, t) for t, _ in turns], axis=0) if turns else zero
        if "n2v_actions" in blocks:
            row["n2v_actions"] = np.mean([vec(ACTION, a) for a in actions], axis=0) if actions else zero
        if "n2v_detected" in blocks:
            row["n2v_detected"] = vec(ISSUE, sub.detected.get(conv))
        if "n2v_device" in blocks:
            row["n2v_device"] = (np.mean([vec(ASSET, dev[0]), vec(PRODUCT, dev[1]), vec(FIRMWARE, dev[2])], axis=0)
                                 if dev else zero)
        if "n2v_own" in blocks:
            row["n2v_own"] = vec(CONVERSATION, conv)
        if "s_actions" in blocks:
            counts = np.array([actions.count(a) for a in ACTION_IDS], dtype=float)
            row["s_actions"] = counts
        if "s_order" in blocks:
            order = np.zeros((POSITIONS, len(ACTION_IDS)))
            for pos, a in enumerate(actions[:POSITIONS]):
                order[pos, ACTION_IDS.index(a)] = 1.0
            row["s_order"] = order.ravel()
        if "s_detected" in blocks:
            row["s_detected"] = onehot(sub.detected.get(conv), issue_ids)
        if "s_stated" in blocks:
            row["s_stated"] = onehot(sub.stated.get(conv), issue_ids)
        if "s_mismatch" in blocks:
            row["s_mismatch"] = np.array([float(sub.stated.get(conv) != sub.detected.get(conv))])
        if "s_turns" in blocks:
            row["s_turns"] = np.array([math.log1p(len(turns))])
        if "s_family" in blocks:
            row["s_family"] = onehot(sub.family.get(dev[1]) if dev else None, list(FAMILIES))
        if "s_firmware" in blocks:
            row["s_firmware"] = onehot(dev[2] if dev else None, firmware_ids)
        for b, v in row.items():
            blocks[b].append(v)
    parts = []
    for b in recipe.active():
        m = np.vstack(blocks[b]) if blocks[b] else np.zeros((0, 1))
        if b in ("s_turns",):  # a scalar: centred and scaled to unit spread, then to its weight
            m = (m - m.mean(axis=0)) / (m.std(axis=0) + 1e-9)
            m = m / max(1.0, float(np.abs(m).max()))
        else:
            m = np.vstack([_unit(r) for r in m]) if len(m) else m
        parts.append(m * recipe.weights[b])
    return ids, (np.hstack(parts) if parts else np.zeros((len(ids), 0)))


def block_widths(recipe: PoolRecipe, dim: int, n_firmware: int) -> dict[str, int]:
    """The width of each active block, in `BLOCKS` order; their sum is the vector's width."""
    width = {
        "n2v_turns": dim, "n2v_actions": dim, "n2v_detected": dim, "n2v_device": dim, "n2v_own": dim,
        "s_actions": len(ACTION_IDS), "s_order": POSITIONS * len(ACTION_IDS), "s_detected": len(ISSUES),
        "s_stated": len(ISSUES), "s_mismatch": 1, "s_turns": 1, "s_family": len(FAMILIES), "s_firmware": n_firmware,
    }
    return {b: width[b] for b in recipe.active()}
