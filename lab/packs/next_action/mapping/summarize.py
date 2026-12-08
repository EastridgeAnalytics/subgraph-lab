"""Cluster summaries (page 09, "The map", step 5): what each cluster and each kept tree node is, in numbers and one
template sentence.

Page 09: "Per cluster: size, defeat rate, mean quality, the most common reported and detected issue, the centroid on the
2-D map, and one sentence from a template built from those numbers only, of the form 'A cluster of N conversations
about restarts; D of them ended in defeat; mean quality Q.' The outcome and quality are read here, after clustering,
to describe a cluster; they never shaped it. The answer key is never read."

`summarize_tree` gives every kept node of the cluster tree (`lab.mapping.tree`), the headline clusters among them, each
described over its full membership, the root's sentence opening "All N conversations"; it is `map_tree.parquet`, from
which the write-back stages each node as a `MapCluster` and `next_action_map` answers.

The map track owns this file.
"""
from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import polars as pl

from lab.packs.next_action.contracts.graph import CONVERSATION, ISSUE, TURN

if TYPE_CHECKING:
    from lab.mapping.pipeline import MapResult
    from lab.packs.next_action.graphdata.frames import GraphFrames

SEQUENCE_LEN = 4  # an action sequence in a summary is its first four actions
SUMMARY_SCHEMA = {"defeat_rate": pl.Float64, "mean_quality": pl.Float64, "top_issue": pl.String,
                  "top_detected": pl.String, "summary": pl.String}


def _name(action_id: str) -> str:
    return action_id.replace("_", " ")


def _sequences(graph: GraphFrames) -> dict[str, tuple[str, ...]]:
    """conversation id -> its actions in turn order."""
    index = dict(zip(graph.nodes[TURN]["turn_id"], graph.nodes[TURN]["index"], strict=True))
    turn_conv = {t: c for c, t in graph.rels["HAS_TURN"].iter_rows()}
    rows: dict[str, list[tuple[int, str]]] = {}
    for turn, action in graph.rels["TOOK"].iter_rows():
        if turn in turn_conv:
            rows.setdefault(turn_conv[turn], []).append((index[turn], action))
    return {c: tuple(a for _, a in sorted(r)) for c, r in rows.items()}


def _top(counter: Counter, n: int = 1) -> list[tuple[str, int]]:
    """The `n` most common, ties by name so the same data gives the same words."""
    return sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def sentence(size: int, overall_defeat: float, defeat_rate: float, mean_quality: float, issues: list[tuple[str, int]],
             detected: list[tuple[str, int]], paths: list[tuple[str, int]], everyone: bool = False) -> str:
    """The template: counts only, no language model. The outcome and quality are read after the cluster is formed.
    `everyone`: the tree's root, every conversation mapped, which has no overall rate to stand against."""
    defeats = round(defeat_rate * size)
    about = issues[0][0].lower() if issues else "no recorded issue"
    text = f"All {size} conversations, most often about {about}" if everyone else (
        f"A cluster of {size} conversations about {about}")
    if detected and detected[0][0] != (issues[0][0] if issues else None):
        text += f" (the agent read it as {detected[0][0].lower()} in {detected[0][1]})"
    text += f"; {defeats} of them ended in defeat ({defeat_rate:.0%}"
    text += ")" if everyone else f", against {overall_defeat:.0%} overall)"
    text += f"; mean quality {mean_quality:.0f}."
    if paths:
        text += " Most common path: " + "; ".join(f"{p} ({n})" for p, n in paths) + "."
    return text


class _Describe:
    """The numbers and the sentence of a set of conversations, from the graph read once."""

    def __init__(self, graph: GraphFrames, conversation_ids: list[str]):
        import numpy as np

        conv = graph.nodes[CONVERSATION].select("conversation_id", "defeat", "quality")
        self.by_id = {r["conversation_id"]: r for r in conv.to_dicts()}
        self.names = dict(zip(graph.nodes[ISSUE]["issue_id"], graph.nodes[ISSUE]["name"], strict=True))
        self.stated = dict(graph.rels["REPORTED"].iter_rows())
        self.detected = dict(graph.rels["DETECTED_AS"].iter_rows())
        self.sequences = _sequences(graph)
        self.overall = (float(np.mean([bool(self.by_id[c]["defeat"]) for c in conversation_ids]))
                        if conversation_ids else 0.0)

    def __call__(self, members: list[str], everyone: bool = False) -> dict:
        """`defeat_rate`, `mean_quality`, `top_issue`, `top_detected`, `summary` of `members` (sorted ids)."""
        import numpy as np

        by_id, names = self.by_id, self.names
        defeat = float(np.mean([bool(by_id[c]["defeat"]) for c in members]))
        quality = float(np.mean([by_id[c]["quality"] for c in members if by_id[c]["quality"] is not None] or [0.0]))
        issues = _top(Counter(names.get(self.stated.get(c), str(self.stated.get(c))) for c in members
                              if c in self.stated))
        reads = _top(Counter(names.get(self.detected.get(c), str(self.detected.get(c))) for c in members
                             if c in self.detected))
        paths = _top(Counter(" > ".join(_name(a) for a in self.sequences.get(c, ())[:SEQUENCE_LEN]) or "no actions"
                             for c in members), 2)
        return {"defeat_rate": defeat, "mean_quality": quality, "top_issue": issues[0][0] if issues else "",
                "top_detected": reads[0][0] if reads else "",
                "summary": sentence(len(members), self.overall, defeat, quality, issues, reads, paths, everyone)}


def summarize_tree(graph: GraphFrames, result: MapResult) -> pl.DataFrame:
    """`map_tree.parquet`: the core's tree table (`MapResult.tree_frame`) with `defeat_rate`, `mean_quality`,
    `top_issue`, `top_detected` and `summary` for every kept node, each over the node's full membership."""
    describe = _Describe(graph, result.ids)
    rows = [describe(sorted(result.ids[r] for r in node.members), everyone=node.level == 0)
            for node in result.tree.nodes]
    return result.tree_frame().hstack(pl.DataFrame(rows, schema=SUMMARY_SCHEMA))
