"""Part B end to end on one run (page 09, "The map").

`map_run(run)`: read the graph from the run's Relate store (`graphdata.frames.read_graph(run.store())`), build the
`HeteroData` of every conversation, embed it (the core's `lab.mapping.embed`), pool one vector per conversation
(`pool.py`, the pack's own), and map the vectors with the core's `lab.mapping.pipeline.map_points` (page 10): a 5-D UMAP
that HDBSCAN clusters, a separate 2-D UMAP for the picture, the cluster tree, and the picture scaled to `MAP_SPAN` (2000)
and spread so no two conversations share a spot. Then it summarizes every kept tree node (`summarize.py`), writes the two
frozen map tables to the run's artifacts (`map_points.parquet` and `map_tree.parquet`), and stages them through the lab's
write-back engine (`writeback.tables.stage_map`): `map_*` on every conversation, a `MapCluster` per tree node,
`SPLITS_INTO` and `HAS_MEMBER`; and each conversation's logged path (`writeback.tables.stage_paths`). It records the
`embed` and `map` steps on the manifest with their counts, and `relate["map"]` says the graph was read from the run's
Relate store. `map_out(run)` is what `next_action_map` returns, read from `map_tree.parquet`.

Bloom's coordinate layout puts a node at `map_x` and `map_y`; UMAP's own range (about 0 to 15) would stack a few hundred
nodes on top of each other. The raw values are not kept in the graph.

The map track owns this file.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from lab.common.log import get_logger
from lab.mapping.layout import MAP_SPAN
from lab.packs.next_action.contracts.api import ClusterRow, NextActionMapOut
from lab.packs.next_action.contracts.graph import FIRMWARE
from lab.packs.next_action.writeback.review import NothingStaged

if TYPE_CHECKING:
    import numpy as np

    from lab.mapping.cluster import Clusters
    from lab.mapping.pipeline import MapResult as CoreMap
    from lab.mapping.tree import MapTree
    from lab.packs.next_action.graphdata.frames import GraphFrames
    from lab.packs.next_action.graphdata.hetero import NextActionHetero
    from lab.packs.next_action.mapping.pool import PoolRecipe
    from lab.packs.next_action.run import NextActionRun
    from lab.settings import Settings

log = get_logger("packs.next_action.map")


class NothingMapped(NothingStaged):
    """The run has not been mapped (409, as the lab's `NothingStaged`)."""


@dataclass
class MapResult:
    ids: list[str]
    vectors: np.ndarray  # [conversations, width]: the pooled vectors
    widths: dict[str, int]
    core: CoreMap  # the core's map of those vectors

    @property
    def reduced(self) -> np.ndarray:  # [conversations, LAB_NEXT_ACTION_UMAP_COMPONENTS]: what HDBSCAN clustered
        return self.core.reduced

    @property
    def xy_raw(self) -> np.ndarray:  # [conversations, 2]: UMAP's own 2-D output
        return self.core.xy_raw

    @property
    def xy(self) -> np.ndarray:  # [conversations, 2]: scaled to MAP_SPAN and spread
        return self.core.xy

    @property
    def clusters(self) -> Clusters:
        return self.core.clusters

    @property
    def tree(self) -> MapTree:
        return self.core.tree


def embed_graph(graph: GraphFrames, settings: Settings, epochs: int | None = None, drop_closing: bool = True
                ) -> tuple[NextActionHetero, dict[str, np.ndarray]]:
    """The whole conversation graph (every conversation, whatever its split) and a Node2Vec vector per node. With
    `drop_closing`, the closing turns (the ones that end a conversation) are not in the graph Node2Vec walks."""
    from lab.mapping.embed import node_embeddings
    from lab.packs.next_action.graphdata.hetero import to_hetero
    from lab.packs.next_action.mapping.pool import without_closing_turns

    hetero = to_hetero(without_closing_turns(graph) if drop_closing else graph)
    return hetero, node_embeddings(hetero, settings.next_action_embedding_dim, settings.next_action_seed, epochs)


def map_vectors(graph: GraphFrames, hetero: NextActionHetero, node_vecs: dict[str, np.ndarray], settings: Settings,
                recipe: PoolRecipe | None = None, run_id: str = "") -> MapResult:
    """Pool, then the core's map. Reads no outcome: the answer is a function of the graph's structure and the seed.
    `run_id` goes into the tree's keys."""
    from lab.mapping.pipeline import map_points
    from lab.packs.next_action.mapping.pool import DEFAULT_RECIPE, block_widths, conversation_vectors

    recipe = recipe or DEFAULT_RECIPE
    ids, vectors = conversation_vectors(graph, hetero, node_vecs, recipe)
    s = settings
    core = map_points(ids, vectors, run_id=run_id, components=s.next_action_umap_components,
                      neighbors=s.next_action_umap_neighbors, min_dist=s.next_action_umap_min_dist,
                      seed=s.next_action_seed, min_cluster_size=s.next_action_hdbscan_min_cluster,
                      min_samples=s.next_action_hdbscan_min_samples,
                      fine_min_cluster_size=s.next_action_hdbscan_fine_min_cluster,
                      xy_min_dist=s.next_action_map_min_dist_2d, xy_spread=s.next_action_map_spread_2d,
                      spread_radius=s.next_action_map_spread_radius, span=MAP_SPAN)
    widths = block_widths(recipe, s.next_action_embedding_dim, graph.nodes[FIRMWARE].height)
    return MapResult(ids=ids, vectors=vectors, widths=widths, core=core)


def tree_table(graph: GraphFrames, result: MapResult) -> pl.DataFrame:
    """`map_tree.parquet`: every kept tree node with the pack's summary columns."""
    from lab.packs.next_action.mapping.summarize import summarize_tree

    return summarize_tree(graph, result.core)


def map_run(run: NextActionRun) -> dict[str, int]:
    """Counts: conversations, clusters (headline), noise, staged rows, tree nodes."""
    from lab.mapping.pipeline import POINTS_FILE, TREE_FILE
    from lab.packs.next_action.graphdata.frames import read_graph
    from lab.packs.next_action.mapping.pool import DEFAULT_RECIPE
    from lab.packs.next_action.writeback.tables import VECTORS_FILE, stage_map, stage_paths
    from lab.settings import get_settings

    settings = get_settings()
    manifest = run.manifest
    try:
        manifest.start("embed")
        run.save()
        conn = run.store(read_only=True)
        try:
            graph = read_graph(conn)
        finally:
            conn.close()
        hetero, node_vecs = embed_graph(graph, settings, drop_closing=DEFAULT_RECIPE.drop_closing)
        nodes = sum(len(k) for k in hetero.keys.values())
        manifest.finish("embed", {"nodes": nodes, "dim": settings.next_action_embedding_dim},
                        note="Node2Vec over the whole conversation graph made homogeneous, seeded")
        manifest.start("map")
        run.save()

        result = map_vectors(graph, hetero, node_vecs, settings, run_id=run.id)
        run.paths.artifacts.mkdir(parents=True, exist_ok=True)
        result.core.points_frame().write_parquet(run.paths.artifacts / POINTS_FILE)
        tree_table(graph, result).write_parquet(run.paths.artifacts / TREE_FILE)
        if run.spec.vectors:
            pl.DataFrame({"conversation_id": result.ids, "vector": result.vectors.astype(float).tolist()},
                         schema={"conversation_id": pl.String, "vector": pl.List(pl.Float64)}
                         ).write_parquet(run.paths.artifacts / VECTORS_FILE)
        noise = int((result.clusters.labels < 0).sum())
        manifest.params.update({"map_span": MAP_SPAN, "vector_dim": int(result.vectors.shape[1]),
                                "vector_recipe": DEFAULT_RECIPE.describe(), "umap_2d_dim": 2,
                                "map_tree": result.tree.route})
        run.save()
        staged = sum(stage_map(run).values()) + sum(stage_paths(run, graph).values())
    except Exception as e:
        run.reload()
        if run.manifest.step("map").status.value != "failed":
            run.manifest.fail("map", f"{type(e).__name__}: {e}"[:500])
        run.save()
        raise
    finally:
        run.close()
    run.reload()
    levels = result.tree.level_counts()
    counts = {"conversations": len(result.ids), "clusters": levels[1], "noise": noise, "staged": staged,
              "tree_nodes": len(result.tree.nodes)}
    manifest = run.manifest
    manifest.finish("map", counts, note=f"vector of {result.vectors.shape[1]}: {DEFAULT_RECIPE.describe()}")
    manifest.relate["map"] = (
        "the graph was read from the run's Relate store through Arrow (filled by relate pull)"
        if run.spec.source == "neo4j" else
        "the graph was read from the run's store through Arrow; the store was built from the generator's frames "
        "(route frames), not pulled with relate pull")
    run.save()
    log.info("mapped %s: %s", run.id, counts)
    return counts


def map_out(run: NextActionRun) -> NextActionMapOut:
    """The run's map from its `map_tree.parquet`, without recomputing it: one row per headline cluster, by label."""
    from lab.contracts.manifest import StepStatus
    from lab.mapping.pipeline import TREE_FILE

    step = run.manifest.step("map")
    if step.status is not StepStatus.DONE:
        raise NothingMapped(f"run {run.id} has no map yet: its map step is {step.status.value}")
    path = run.paths.artifacts / TREE_FILE
    tree = pl.read_parquet(path) if path.is_file() else None
    rows = [] if tree is None else [ClusterRow(**{k: r[k] for k in ClusterRow.model_fields})
                                    for r in tree.filter(pl.col("headline")).sort("label").to_dicts()]
    conversations, noise = step.counts.get("conversations", 0), step.counts.get("noise", 0)
    return NextActionMapOut(run_id=run.id, conversations=conversations, clustered=conversations - noise, noise=noise,
                     clusters=rows, params=dict(run.manifest.params))
