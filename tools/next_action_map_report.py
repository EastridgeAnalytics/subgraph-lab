"""Measure the conversation map against the generator's answer key (page 09, "The map").

The map never reads the answer key; this script does, afterwards, to say whether a person looking at the map could see the
planted failure patterns. For each pattern it reports how many conversations carry it, the cluster that holds most of them,
the share of the pattern in that cluster (recall), the share of the cluster that is the pattern (purity), and that cluster's
defeat rate against the overall one. It also reports how many clusters there are and the noise share, and, on the 2-D
picture, how often a conversation's ten nearest neighbours share its cluster and its pattern. Then the cluster tree (how it
was built, nodes per level, and the finer tree scikit-learn condensed) and the spread of the picture: spots (a point joins
the first spot whose first point is within 12 units, else starts one; 700 spots means every point stands alone), the
biggest spot, the median distance to the nearest point, and the share of points nearer than 5 units to another.

    uv run python tools/next_action_map_report.py --size default
    uv run python tools/next_action_map_report.py --frames C:/path/to/generator/folder --recipe default
    uv run python tools/next_action_map_report.py --size default --compare   # every recipe in RECIPES, side by side
    uv run python tools/next_action_map_report.py --size default --weights s_order=1,s_detected=1,n2v_own=0.5
    uv run python tools/next_action_map_report.py --size default --seed 7 --min-cluster 10,15,20,30   # the sweep
    uv run python tools/next_action_map_report.py --size default --spread-sweep 0.1:1:0,0.99:2:0,0.99:2:6

`--size` generates the frames into a temporary folder (with `--seed`, that data seed; default LAB_NEXT_ACTION_SEED); `--frames`
reads a folder the generator wrote. `--min-cluster` runs HDBSCAN at each listed minimum cluster size on the same vectors
and ends with one table and the rule page 09 uses to choose the default: P1, P2 and P4 each keep at least 60% of their
conversations in one cluster, P1's and P2's clusters keep a defeat rate above the overall one, and noise stays at or under
10%. `--spread-sweep` redraws only the 2-D picture of the same map for each `min_dist:spread:radius` (the 2-D UMAP's minimum
distance and spread, then the fan-out radius in map units) and prints the spread numbers and the neighbour agreement of
each, against the same clusters. Same seed and size give the same numbers on the same machine.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("DO_NOT_TRACK", "1")

# Named recipes, in the order they were tried while building the map: (block weights, drop the closing turn, gate the
# device on a lookup). Blocks are in `lab.packs.next_action.mapping.pool`; `default` is the package's DEFAULT_RECIPE.
N2V = {"n2v_turns": 1, "n2v_actions": 1, "n2v_detected": 1, "n2v_device": 1, "n2v_own": 1}
STRUCT = {"s_order": 1, "s_actions": 1, "s_detected": 1, "s_stated": 1, "s_mismatch": 1, "s_turns": 1, "s_family": 1,
          "s_firmware": 1}
RECIPES: dict[str, tuple[dict[str, float], bool, bool]] = {
    "1_node2vec_pooled_closing_kept": (N2V, False, False),
    "2_node2vec_pooled_closing_dropped": (N2V, True, False),
    "3_structure_closing_kept": (STRUCT, False, False),
    "4_structure_closing_dropped": (STRUCT, True, False),
    "5_structure_dropped_device_gated": (STRUCT, True, True),
    "6_structure_plus_n2v_actions": ({**STRUCT, "n2v_actions": 0.5}, True, False),
    "7_structure_light_order": ({**STRUCT, "s_order": 0.5, "s_actions": 0.5}, True, False),
    "8_light_order_plus_n2v_actions": ({**STRUCT, "s_order": 0.5, "s_actions": 0.5, "n2v_actions": 0.5}, True, False),
    "9_issue_device_light_path_plus_n2v": ({"s_detected": 1, "s_stated": 1, "s_mismatch": 1, "s_family": 1,
                                            "s_firmware": 1, "s_actions": 0.5, "s_order": 0.5, "n2v_actions": 0.5,
                                            "n2v_turns": 0.5}, True, False),
    "10_issue_heavy": ({"s_detected": 2, "s_stated": 1, "s_mismatch": 1, "s_family": 1, "s_firmware": 1, "s_order": 0.5,
                        "s_actions": 0.5, "n2v_actions": 0.5}, True, False),
    "11_issue_heavy_no_turns": ({"s_detected": 2, "s_stated": 2, "s_mismatch": 1, "s_family": 1, "s_firmware": 1,
                                 "s_order": 1, "n2v_actions": 0.5}, True, False),
    "12_6_without_turn_count": ({**{k: v for k, v in STRUCT.items() if k != "s_turns"}, "n2v_actions": 0.5}, True, False),
    "default": ({}, True, False),  # filled from the package's DEFAULT_RECIPE below
}


def measure(ids, labels, xy, key, conv, k: int = 10) -> dict:
    """The numbers of done-means 2, from the map's output and the answer key. `key` and `conv` are Polars frames."""
    import numpy as np
    import polars as pl

    labels = np.asarray(labels)
    frame = pl.DataFrame({"conversation_id": ids, "cluster": labels.tolist()}).join(
        key.select("conversation_id", "pattern"), on="conversation_id").join(
        conv.select("conversation_id", "defeat"), on="conversation_id")
    overall = float(frame["defeat"].mean())
    clusters = sorted(set(labels.tolist()) - {-1})
    out = {"conversations": len(ids), "clusters": len(clusters), "noise": int((labels < 0).sum()),
           "noise_share": float((labels < 0).mean()), "overall_defeat": overall, "patterns": {}}
    for pattern in sorted(frame["pattern"].unique().to_list()):
        mine = frame.filter(pl.col("pattern") == pattern)
        in_cluster = mine.filter(pl.col("cluster") >= 0).group_by("cluster").agg(pl.len().alias("n")).sort("n", descending=True)
        row = {"n": mine.height, "defeat": float(mine["defeat"].mean()),
               "noise_share": float((mine["cluster"] < 0).mean())}
        if in_cluster.height:
            best = int(in_cluster["cluster"][0])
            members = frame.filter(pl.col("cluster") == best)
            row.update(cluster=best, share_in_cluster=int(in_cluster["n"][0]) / mine.height,
                       cluster_size=members.height,
                       purity=float((members["pattern"] == pattern).mean()),
                       cluster_defeat=float(members["defeat"].mean()))
        out["patterns"][pattern] = row
    pats = np.array(frame["pattern"].to_list())
    xy = np.asarray(xy)
    d = ((xy[:, None, :] - xy[None, :, :]) ** 2).sum(-1)
    np.fill_diagonal(d, np.inf)
    near = np.argsort(d, axis=1)[:, :k]
    same_p = (pats[near] == pats[:, None]).mean(axis=1)
    inside = labels >= 0
    same_c = ((labels[near] == labels[:, None]) & inside[:, None]).mean(axis=1)
    out["map_2d"] = {"knn": k, "same_pattern": float(same_p.mean()),
                     "same_cluster_of_clustered": float(same_c[inside].mean()) if inside.any() else 0.0,
                     "same_pattern_by_pattern": {p: float(same_p[pats == p].mean()) for p in sorted(set(pats))}}
    return out


SPOT = 12.0  # a spot: points within this many map units of its first point
NEAR = 5.0  # two points nearer than this are hard to tell apart on the picture


def spread_numbers(xy) -> dict:
    """Spots, the biggest spot, the median nearest-point distance and the share of points nearer than `NEAR` to another,
    on map coordinates. Spots are counted greedily, in row order, as the 6 December probe counted them."""
    import numpy as np
    from scipy.spatial import cKDTree

    xy = np.asarray(xy, dtype=float)
    seeds: list[list[float]] = []
    for x, y in xy:
        for s in seeds:
            if np.hypot(s[0] - x, s[1] - y) < SPOT:
                s[2] += 1
                break
        else:
            seeds.append([x, y, 1])
    nearest = cKDTree(xy).query(xy, k=2)[0][:, 1] if len(xy) > 1 else np.zeros(len(xy))
    return {"spots": len(seeds), "biggest_spot": int(max((s[2] for s in seeds), default=0)),
            "median_nearest": float(np.median(nearest)) if len(xy) else 0.0,
            "share_nearer_than_5": float((nearest < NEAR).mean()) if len(xy) else 0.0,
            "closest": float(nearest.min()) if len(xy) else 0.0}


def tree_numbers(tree) -> dict:
    counts = tree.level_counts()
    return {"route": tree.route, "nodes": len(tree.nodes), "root": counts[0], "headline": counts[1], "finer": counts[2],
            "depth": tree.depth, "fine_min_cluster": tree.fine_min_cluster_size, "fine_tree": dict(tree.fine)}


def render_tree_and_spread(t: dict, s: dict) -> str:
    fine = t["fine_tree"]
    condensed = (f"; the finer tree scikit-learn condensed at {t['fine_min_cluster']}: {fine['nodes']} nodes, depth "
                 f"{fine['depth']}, {fine['leaves']} leaves" if "nodes" in fine else "")
    return (f"  tree ({t['route']}): {t['nodes']} nodes kept, {t['root']} root, {t['headline']} headline, {t['finer']} "
            f"finer; depth {t['depth']}{condensed}\n"
            f"  spread: {s['spots']} spots within {SPOT:g} units, biggest {s['biggest_spot']}; median nearest "
            f"{s['median_nearest']:.1f}; {s['share_nearer_than_5']:.0%} nearer than {NEAR:g}; closest pair {s['closest']:.2f}")


def spread_sweep(result, settings, variants: list[tuple[float, float, float]], key, conv) -> list[dict]:
    """The same map's 2-D picture redrawn per (min_dist, spread, radius); the clusters stay the map's own."""
    import numpy as np

    from lab.mapping.layout import MAP_SPAN, scale_xy, spread
    from lab.mapping.reduce import reduce

    rows = []
    for md, sp, radius in variants:
        raw = reduce(result.vectors, 2, neighbors=settings.next_action_umap_neighbors, min_dist=md,
                     seed=settings.next_action_seed, spread=sp)
        xy = scale_xy(raw, MAP_SPAN)
        fanned = spread(xy, result.ids, radius)
        if not np.array_equal(fanned, xy):
            xy = scale_xy(fanned, MAP_SPAN)
        m = measure(result.ids, result.clusters.labels, xy, key, conv)
        rows.append({"min_dist": md, "spread": sp, "radius": radius, **spread_numbers(xy),
                     "same_cluster": m["map_2d"]["same_cluster_of_clustered"],
                     "same_pattern": m["map_2d"]["same_pattern"]})
    return rows


def render_sweep(rows: list[dict]) -> str:
    lines = ["spread sweep: 2-D min_dist | spread | radius | spots | biggest | median nearest | nearer than 5 | "
             "closest | 10-NN same cluster | 10-NN same pattern"]
    for r in rows:
        lines.append(f"  {r['min_dist']:>5g} | {r['spread']:>4g} | {r['radius']:>4g} | {r['spots']:>4} | "
                     f"{r['biggest_spot']:>3} | {r['median_nearest']:>6.1f} | {r['share_nearer_than_5']:>4.0%} | "
                     f"{r['closest']:>6.2f} | {r['same_cluster']:.1%} | {r['same_pattern']:.1%}")
    return "\n".join(lines)


def render(name: str, width: int, m: dict) -> str:
    lines = [f"recipe {name}: vector of {width}; {m['clusters']} clusters; noise {m['noise']} of {m['conversations']} "
             f"({m['noise_share']:.0%}); overall defeat {m['overall_defeat']:.0%}",
             "  pattern  n   defeat  in-noise  best cluster (size)  share-of-pattern  purity  cluster defeat"]
    for p, r in m["patterns"].items():
        if "cluster" in r:
            lines.append(f"  {p:<7} {r['n']:>3}  {r['defeat']:>5.0%}  {r['noise_share']:>7.0%}   "
                         f"{r['cluster']:>4} ({r['cluster_size']:>3})          {r['share_in_cluster']:>9.0%}      "
                         f"{r['purity']:>5.0%}   {r['cluster_defeat']:>9.0%}")
        else:
            lines.append(f"  {p:<7} {r['n']:>3}  {r['defeat']:>5.0%}  {r['noise_share']:>7.0%}   none")
    g = m["map_2d"]
    lines.append(f"  2-D picture: of each conversation's {g['knn']} nearest neighbours, {g['same_pattern']:.0%} share its "
                 f"pattern and {g['same_cluster_of_clustered']:.0%} share its cluster (clustered ones)")
    return "\n".join(lines)


def passes(m: dict) -> tuple[bool, list[str]]:
    """Page 09's rule for the default cluster size: (passes, the reasons it does not)."""
    why = []
    for p in ("P1", "P2", "P4"):
        r = m["patterns"].get(p, {})
        if r.get("share_in_cluster", 0.0) < 0.6:
            why.append(f"{p} {r.get('share_in_cluster', 0.0):.0%} in one cluster")
    for p in ("P1", "P2"):
        r = m["patterns"].get(p, {})
        if r.get("cluster_defeat", 0.0) <= m["overall_defeat"]:
            why.append(f"{p} cluster defeat {r.get('cluster_defeat', 0.0):.0%} not above {m['overall_defeat']:.0%}")
    if m["noise_share"] > 0.10:
        why.append(f"noise {m['noise_share']:.0%}")
    return not why, why


def sweep_table(results: dict) -> str:
    lines = ["sweep: min cluster | clusters | noise | P1 share of n in cluster size, its defeat | P2 ... | P4 ... | "
             "overall defeat | passes"]
    for m in results.values():
        ok, why = passes(m)
        cells = []
        for p in ("P1", "P2", "P4"):
            r = m["patterns"].get(p, {})
            cells.append(f"{r.get('share_in_cluster', 0.0):.0%} of {r.get('n', 0)} in {r.get('cluster_size', 0)}, "
                         f"{r.get('cluster_defeat', 0.0):.0%}")
        lines.append(f"  {m['min_cluster']:>3} | {m['clusters']:>3} | {m['noise']} ({m['noise_share']:.0%}) | "
                     + " | ".join(cells) + f" | {m['overall_defeat']:.0%} | " + ("yes" if ok else "no: " + "; ".join(why)))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--size", choices=["small", "default"], help="generate the stub's frames into a temp folder")
    src.add_argument("--frames", help="a generator folder (with answer_key.parquet)")
    p.add_argument("--recipe", default="default", help=f"one of {', '.join(RECIPES)}")
    p.add_argument("--weights", default=None, help="block weights, e.g. s_order=1,n2v_own=0.5 (overrides --recipe)")
    p.add_argument("--keep-closing", action="store_true", help="with --weights: keep the closing turns")
    p.add_argument("--device-gate", action="store_true", help="with --weights: device only once looked up")
    p.add_argument("--compare", action="store_true", help="every named recipe, side by side")
    p.add_argument("--only", default=None, help="with --compare: only these recipes, comma separated (by number prefix)")
    p.add_argument("--epochs", type=int, default=None, help="Node2Vec epochs (default: the example's)")
    p.add_argument("--json", default=None, help="also write the numbers to this file")
    p.add_argument("--seed", type=int, default=None, help="with --size: the data seed (default LAB_NEXT_ACTION_SEED)")
    p.add_argument("--min-cluster", default=None,
                   help="HDBSCAN minimum cluster sizes to sweep, comma separated (default LAB_NEXT_ACTION_HDBSCAN_MIN_CLUSTER)")
    p.add_argument("--spread-sweep", default=None,
                   help="2-D pictures to try on the same map, comma separated min_dist:spread:radius, e.g. 0.99:2:6")
    a = p.parse_args(argv)

    import json

    import polars as pl

    from lab.common.store import open_store
    from lab.packs.next_action.graphdata.frames import read_graph
    from lab.packs.next_action.graphdata.store import build_store
    from lab.packs.next_action.mapping.pipeline import embed_graph, map_vectors
    from lab.packs.next_action.mapping.pool import DEFAULT_RECIPE, PoolRecipe
    from lab.packs.next_action.sim.writer import generate
    from lab.settings import get_settings

    RECIPES["default"] = (dict(DEFAULT_RECIPE.weights), DEFAULT_RECIPE.drop_closing, DEFAULT_RECIPE.device_gate)
    settings = get_settings()
    with tempfile.TemporaryDirectory(prefix="next-action-map-report-") as tmp:
        tmp = Path(tmp)
        if a.size:
            frames = tmp / "frames"
            generate(frames, a.size, a.seed)
        else:
            frames = Path(a.frames)
        build_store(frames, tmp / "store")
        conn = open_store(tmp / "store", read_only=True)
        try:
            graph = read_graph(conn)
        finally:
            conn.close()
        key = pl.read_parquet(frames / "answer_key.parquet")  # the answer key: read here and nowhere in mapping/
        conv = graph.nodes["Conversation"]
        embedded: dict[bool, tuple] = {}  # drop_closing -> (hetero, node vectors): the graph Node2Vec walks differs

        if a.weights:
            custom = {k: float(v) for k, v in (kv.split("=") for kv in a.weights.split(","))}
            chosen = {"custom": (custom, not a.keep_closing, a.device_gate)}
        elif a.compare:
            chosen = RECIPES
            if a.only:
                wanted = tuple(a.only.split(","))
                chosen = {k: v for k, v in RECIPES.items() if k.startswith(wanted)}
        else:
            chosen = {a.recipe: RECIPES[a.recipe]}
        sizes = ([int(v) for v in a.min_cluster.split(",")] if a.min_cluster
                 else [settings.next_action_hdbscan_min_cluster])
        print(f"data: {frames} (seed {a.seed if a.size and a.seed is not None else 'of the folder'}); min samples "
              f"{settings.next_action_hdbscan_min_samples}; min cluster {', '.join(map(str, sizes))}; finer tree at "
              f"{settings.next_action_hdbscan_fine_min_cluster}; 2-D min_dist {settings.next_action_map_min_dist_2d}, "
              f"spread {settings.next_action_map_spread_2d}, fan-out radius {settings.next_action_map_spread_radius}\n",
              flush=True)
        results = {}
        last = None
        for name, (weights, drop, gate) in chosen.items():
            if drop not in embedded:
                embedded[drop] = embed_graph(graph, settings, a.epochs, drop_closing=drop)
            hetero, node_vecs = embedded[drop]
            for size in sizes:
                run_settings = settings.model_copy(update={"next_action_hdbscan_min_cluster": size})
                r = map_vectors(graph, hetero, node_vecs, run_settings,
                                PoolRecipe(weights=weights, drop_closing=drop, device_gate=gate), run_id="map-report")
                m = measure(r.ids, r.clusters.labels, r.xy, key, conv)
                m["vector_dim"] = int(r.vectors.shape[1])
                m["blocks"] = r.widths
                m["min_cluster"], m["min_samples"] = size, settings.next_action_hdbscan_min_samples
                m["tree"], m["spread"] = tree_numbers(r.tree), spread_numbers(r.xy)
                label = name if len(sizes) == 1 else f"{name} @ min cluster {size}"
                results[label] = m
                last = (r, run_settings)
                print(render(label, m["vector_dim"], m), flush=True)
                print(render_tree_and_spread(m["tree"], m["spread"]), flush=True)
                print("  made of: " + ", ".join(f"{b} {w}" for b, w in r.widths.items()) + "\n", flush=True)
        if len(sizes) > 1:
            print(sweep_table(results), flush=True)
        if a.spread_sweep and last is not None:
            variants = [tuple(float(v) for v in item.split(":")) for item in a.spread_sweep.split(",")]
            rows = spread_sweep(last[0], last[1], variants, key, conv)
            print(render_sweep(rows), flush=True)
            results["spread_sweep"] = rows
        if a.json:
            Path(a.json).write_text(json.dumps(results, indent=2, sort_keys=True), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
