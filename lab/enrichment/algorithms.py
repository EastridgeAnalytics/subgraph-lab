"""Local Python graph data science algorithms over a pulled Relate subgraph.

Supports PageRank, Louvain communities, Betweenness centrality, Weakly connected components, Degree centrality,
Triangle count & clustering, and Node2Vec structural embeddings (PyTorch Geometric Node2Vec with a deterministic
spectral/SVD fallback when torch_geometric is absent or the subgraph has no edges).
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import networkx as nx
import numpy as np

from lab.enrichment.contracts import AlgorithmId


@dataclass
class NodeEnrichment:
    node_id: str
    label: str
    key_prop: str | None
    key_value: str | int | None
    pagerank: float | None = None
    community: int | None = None
    betweenness: float | None = None
    component: int | None = None
    degree: int | None = None
    degree_centrality: float | None = None
    triangles: int | None = None
    clustering: float | None = None
    embedding: list[float] | None = None


@dataclass
class AlgoOutcome:
    nodes: dict[str, NodeEnrichment] = field(default_factory=dict)
    communities_count: int | None = None
    components_count: int | None = None
    max_pagerank: float | None = None
    embedding_dim: int | None = None
    embedding_backend: str | None = None
    weight_property: str | None = None


def _clean_float(v: float, digits: int = 6) -> float:
    if not math.isfinite(v):
        return 0.0
    return round(float(v), digits)


def _clean_weight(raw: Any) -> float:
    """Return a finite positive float edge weight, defaulting unweighted or non-positive links to 1.0."""
    if isinstance(raw, int | float) and not isinstance(raw, bool):
        f = float(raw)
        if math.isfinite(f) and f > 0.0:
            return f
    return 1.0


def _compute_embeddings(
    node_ids: list[str],
    edges: list[tuple[str, str]],
    dim: int,
    seed: int,
) -> tuple[dict[str, list[float]], str]:
    n = len(node_ids)
    if n == 0:
        return {}, "empty"
    idx_of = {nid: i for i, nid in enumerate(node_ids)}
    pairs: list[tuple[int, int]] = []
    for u, v in edges:
        if u in idx_of and v in idx_of and u != v:
            pairs.append((idx_of[u], idx_of[v]))

    # Prefer PyTorch Geometric Node2Vec (same engine as lab.mapping.embed) when edges exist
    if pairs and n >= 3:
        try:
            import torch

            from lab.mapping.embed import embed

            src = [u for u, _ in pairs] + [v for _, v in pairs]
            dst = [v for _, v in pairs] + [u for u, _ in pairs]
            edge_index = torch.tensor([src, dst], dtype=torch.long)
            flat = SimpleNamespace(data=SimpleNamespace(edge_index=edge_index, num_nodes=n))
            z = embed(flat, dim=dim, seed=seed, epochs=5).numpy()
            # L2 normalize rows cleanly so cosine similarity works directly in vector indexes
            norms = np.linalg.norm(z, axis=1, keepdims=True)
            norms = np.where(norms > 1e-12, norms, 1.0)
            z = z / norms
            out = {nid: [round(float(x), 5) for x in z[i]] for i, nid in enumerate(node_ids)}
            return out, "pyg_node2vec"
        except Exception:  # noqa: BLE001 (fallback to deterministic spectral/SVD embedding)
            pass

    # Deterministic spectral / random-projection fallback (works even in minimal environments or 0-edge slices)
    rng = np.random.default_rng(seed)
    proj = rng.normal(0.0, 1.0 / math.sqrt(max(1, dim)), size=(n, dim))
    if pairs:
        adj = np.zeros((n, n), dtype=np.float64)
        for u, v in pairs:
            adj[u, v] = 1.0
            adj[v, u] = 1.0
        deg = adj.sum(axis=1, keepdims=True)
        inv_sqrt = np.where(deg > 0, 1.0 / np.sqrt(np.maximum(deg, 1.0)), 0.0)
        norm_adj = inv_sqrt * adj * inv_sqrt.T
        # Two-step FastRP-style structural propagation
        z = 0.5 * proj + 0.35 * (norm_adj @ proj) + 0.15 * (norm_adj @ (norm_adj @ proj))
    else:
        z = proj
    norms = np.linalg.norm(z, axis=1, keepdims=True)
    norms = np.where(norms > 1e-12, norms, 1.0)
    z = z / norms
    out = {nid: [round(float(x), 5) for x in z[i]] for i, nid in enumerate(node_ids)}
    return out, "fastrp_spectral"


def run_algorithms(
    node_records: list[dict[str, Any]],
    edge_records: Sequence[tuple[str, str] | tuple[str, str, float | int | None]],
    algorithms: list[AlgorithmId],
    *,
    weight_property: str | None = None,
    embedding_dim: int = 32,
    seed: int = 42,
) -> AlgoOutcome:
    """Execute the requested graph data science algorithms over the pulled subgraph.

    When `weight_property` is set or 3-tuple `(u, v, weight)` edges are passed, PageRank and Louvain incorporate
    positive numeric edge weights (accumulating parallel edges and defaulting unweighted structural edges to `1.0`).
    """
    algo_set = set(algorithms)
    g_dir = nx.DiGraph()
    g_undir = nx.Graph()

    enrichments: dict[str, NodeEnrichment] = {}
    node_ids: list[str] = []
    for rec in node_records:
        nid = str(rec["node_id"])
        node_ids.append(nid)
        g_dir.add_node(nid)
        g_undir.add_node(nid)
        enrichments[nid] = NodeEnrichment(
            node_id=nid,
            label=str(rec["label"]),
            key_prop=rec.get("key_prop"),
            key_value=rec.get("key_value"),
        )

    use_weights = weight_property is not None or any(len(edge) >= 3 for edge in edge_records)
    plain_edges: list[tuple[str, str]] = []
    for edge in edge_records:
        u, v = edge[0], edge[1]
        if u in enrichments and v in enrichments:
            plain_edges.append((u, v))
            w = _clean_weight(edge[2]) if len(edge) >= 3 else 1.0
            if use_weights and g_dir.has_edge(u, v):
                g_dir[u][v]["weight"] += w
            else:
                g_dir.add_edge(u, v, weight=w)
            if u != v:
                if use_weights and g_undir.has_edge(u, v):
                    g_undir[u][v]["weight"] += w
                else:
                    g_undir.add_edge(u, v, weight=w)

    weight_attr = "weight" if use_weights else None
    outcome = AlgoOutcome(nodes=enrichments, weight_property=weight_property)
    n_nodes = len(node_ids)
    if n_nodes == 0:
        return outcome

    # 1. PageRank
    if "pagerank" in algo_set:
        if g_dir.number_of_edges() > 0:
            try:
                pr = nx.pagerank(g_dir, alpha=0.85, max_iter=100, weight=weight_attr)
            except nx.PowerIterationFailedConvergence:
                pr = nx.pagerank(g_dir, alpha=0.85, max_iter=200, tol=1e-4, weight=weight_attr)
        else:
            pr = {nid: 1.0 / n_nodes for nid in node_ids}
        max_pr = 0.0
        for nid, val in pr.items():
            c = _clean_float(val, 6)
            enrichments[nid].pagerank = c
            if c > max_pr:
                max_pr = c
        outcome.max_pagerank = max_pr

    # 2. Louvain communities (sorted largest-first so Community 0 is the biggest)
    if "louvain" in algo_set:
        if g_undir.number_of_edges() > 0:
            comms = list(nx.community.louvain_communities(g_undir, weight=weight_attr, seed=seed))
        else:
            comms = [{nid} for nid in node_ids]
        comms.sort(key=lambda c: (-len(c), sorted(c)[0]))
        for cid, members in enumerate(comms):
            for nid in members:
                enrichments[nid].community = cid
        outcome.communities_count = len(comms)

    # 3. Betweenness centrality (sampled cleanly on larger subgraphs so UI stays snappy)
    if "betweenness" in algo_set:
        if g_undir.number_of_edges() > 0 and n_nodes > 2:
            k_sample = min(200, n_nodes) if n_nodes > 400 else None
            bc = nx.betweenness_centrality(g_undir, k=k_sample, normalized=True, seed=seed)
        else:
            bc = {nid: 0.0 for nid in node_ids}
        for nid, val in bc.items():
            enrichments[nid].betweenness = _clean_float(val, 6)

    # 4. Weakly connected components (sorted largest-first so Component 0 is the main island)
    if "wcc" in algo_set:
        comps = list(nx.connected_components(g_undir))
        comps.sort(key=lambda c: (-len(c), sorted(c)[0]))
        for cid, members in enumerate(comps):
            for nid in members:
                enrichments[nid].component = cid
        outcome.components_count = len(comps)

    # 5. Degree centrality
    if "degree" in algo_set:
        dc = nx.degree_centrality(g_undir) if n_nodes > 1 else {nid: 0.0 for nid in node_ids}
        for nid in node_ids:
            enrichments[nid].degree = int(g_undir.degree(nid))
            enrichments[nid].degree_centrality = _clean_float(dc.get(nid, 0.0), 6)

    # 6. Triangle count & clustering coefficient
    if "triangles" in algo_set:
        tri = nx.triangles(g_undir)
        clu = nx.clustering(g_undir)
        for nid in node_ids:
            enrichments[nid].triangles = int(tri.get(nid, 0))
            enrichments[nid].clustering = _clean_float(clu.get(nid, 0.0), 6)

    # 7. Node2Vec structural embeddings
    if "node2vec" in algo_set:
        vecs, backend = _compute_embeddings(node_ids, plain_edges, dim=embedding_dim, seed=seed)
        for nid, vec in vecs.items():
            enrichments[nid].embedding = vec
        outcome.embedding_dim = embedding_dim
        outcome.embedding_backend = backend

    return outcome
