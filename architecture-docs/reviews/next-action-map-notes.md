# Maps and GNNs become core capabilities

6 December 2026, branch `track/na-map` (from `next-action` at `cd83212`). The map, the cluster tree and the GNN encoder
move out of the next-best-action pack into `lab/mapping/` and `lab/gnn/`, which take every number as an argument, read
no setting and name no example. The pack keeps its vector, its summaries, its features and its head, and calls the core.
The write-back is unchanged: the map step still stages the headline clusters exactly as before, and also writes the two
frozen tables `artifacts/map_points.parquet` and `artifacts/map_tree.parquet` for the write-back builder to read.
The new page is [10](../10-maps-and-gnns.md). This file does not edit 07, 08, 99 or the root README.

## Decisions, proposed for 08

For whoever numbers them.

> **Maps and GNNs are capabilities of the lab, not of one example.** `lab/mapping/` holds Node2Vec over any
> heterogeneous graph, the UMAP reductions, one HDBSCAN fit, the cluster tree, the 2-D layout and one entry point,
> `map_points`; `lab/gnn/` holds frames to `HeteroData`, a heterogeneous GraphSAGE encoder and saved weights with a
> content hash. Both take their numbers as arguments, read no setting and name no example; a test scans them for an
> import of a pack and for an example's words. An example builds the vectors or the head and describes what comes back.
> The next-best-action pack's model composes the core encoder with its head; the encoder is built first, so the same
> seed trains the same weights (measured on seed 42: every tensor equal), and the hash, which reads tensor names, moved
> from `cb3067c5a8b480c6` to `7b4d49db7fb105c5`.

> **The cluster tree keeps three tiers from one fit.** The headline clusters' HDBSCAN fit is condensed again at
> `LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER` (10) with scikit-learn's `_condense_tree`. Kept: the root, the headline
> clusters (each an exact node of the finer tree), and the finer tree's leaves under their nearest headline ancestor or
> the root. Each member attaches once, to the deepest kept node that holds it. A node's key is sha1(run id | lowest
> member key | size), because the run id and lowest member alone give a parent and its child one key. On seed 42: 1 root,
> 11 headline, 33 finer nodes (the finer tree itself: 69 nodes, depth 13, 35 leaves). The internals are guarded by a test
> and, missing at run time, replaced by two public fits, logged.

> **The picture spreads; the clusters do not move.** The 2-D UMAP has its own minimum distance and spread
> (`LAB_NEXT_ACTION_MAP_MIN_DIST_2D`, `LAB_NEXT_ACTION_MAP_SPREAD_2D`), then points still closer than
> `LAB_NEXT_ACTION_MAP_SPREAD_RADIUS` map units fan out on a golden-angle spiral, in key order, so no two conversations
> share a spot. Defaults 0.5, 1.5 and 6, chosen on data seed 42: of the twelve settings measured (page 10), the only
> one that leaves no two conversations within 5 units (closest pair 5.96; before, 98.7% of conversations had a
> neighbour that close and the biggest stack held 36) and keeps the 2-D neighbours' cluster agreement at or above 99%
> (99.09%, before 99.17%). The cost: pattern agreement from 96.19% to 95.74%.

## Rows proposed for 07

| Setting | Default | What it is |
|---|---|---|
| `LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER` | 10 | The cluster tree's finer tier: the minimum cluster size the headline fit is condensed again at ([10](10-maps-and-gnns.md)) |
| `LAB_NEXT_ACTION_MAP_MIN_DIST_2D` · `LAB_NEXT_ACTION_MAP_SPREAD_2D` · `LAB_NEXT_ACTION_MAP_SPREAD_RADIUS` | 0.5 · 1.5 · 6 | The 2-D picture only: its UMAP's minimum distance and spread, and the map units within which points fan out so none share a spot. The clusters come from the 5-D reduction and do not move |

The row for `LAB_NEXT_ACTION_EMBEDDING_DIM` and the UMAP settings could then say "minimum distance (the 5-D one)".

## For 99 and the READMEs

- 99: a row or a line for "Maps and GNNs as core capabilities": built, `lab/mapping/`, `lab/gnn/`, page 10; the pack
  uses them; the payments example does not yet.
- `lab/README.md`, a row after `roundtrip/`:
  `| mapping/, gnn/ | The map (Node2Vec, UMAP, HDBSCAN, the cluster tree, the spread 2-D layout, map_points) and the GNN (frames to HeteroData, the heterogeneous encoder, saved weights). No pack, no example | [10](../architecture-docs/10-maps-and-gnns.md) | tests/core/test_mapping_*.py, tests/core/test_gnn_*.py |`
- `tests/README.md`, a row: `| core/ | The core's map and GNN on synthetic data, and the scikit-learn internals the tree reads | uv run pytest -q tests/core |`
  (left alone here because the fraud move reshapes `tests/`).
- 08's open question "Whether the 2-D map keeps HDBSCAN's clusters apart in Bloom": its "What depends on it" cell could
  read "On the spread coordinates, 99.1% of a conversation's ten nearest neighbours share its cluster at seed 42 (99.2%
  before the spread) and no two sit within 5 units; nobody has looked in Bloom".
- 09: edited here, in "The map" (steps 3 to 5 and the seed-42 paragraph) and "Learning" (step 2 and the checkpoint
  paragraph), only where the move made it wrong. "Written back", "What goes back" and "See it in Bloom" are untouched:
  the staging is as before, and they belong to the write-back builder.

## Measured

Every number on page 10's "Measured" came from these runs, on one machine, data seed 42, the frames regenerated as below:

| What | Command | Result | Wall time |
|---|---|---|---|
| Training before the move | `python -m lab.packs.next_action train --frames <folder> --evaluate` at `cd83212` | run `run-20261206T203843Z-7299a8`, model `cb3067c5a8b480c6`, baseline `b998fd8f73e50214`, 183.9 s training | 6 min 17 s |
| Training after the move | the same, on this branch | run `run-20261206T205912Z-63d97d`, model `7b4d49db7fb105c5`, baseline `ac0fb78222a5f91b`, 202.4 s training (a busier machine) | 7 min 16 s |
| The comparison | both checkpoints loaded, names mapped `inp.`/`ids.`/`convs.` to `encoder.` | 176 and 38 tensors equal; loss per epoch equal; `evaluation.json` differs only in run id, hashes, `evaluated_at` and seconds | |
| Map report, old picture settings | `tools/next_action_map_report.py --frames <folder> --spread-sweep ...` twice, quiet machine | the cluster table of 09 to the digit; the tree; the sweep rows identical across both runs | 3 min 40 s, 3 min 28 s |
| Map report, the defaults | the same with the three new settings at 0.5, 1.5, 6, twice by environment and once as the committed defaults | three identical runs: 178 spots, biggest 10, median nearest 6.41, none nearer than 5, closest 5.96, cluster agreement 99.09%, pattern 95.74% | 1 min 46 s, 1 min 30 s, 1 min 23 s |

Test counts and timings are in the track's report.

## Noticed, not changed

- The shared seed-42 frames at the job's `work/frames-seed42` were written when the pack was named differently: their
  `generator.json` says the old pack name, which the current `GeneratorMeta` refuses. Regenerating with
  `python -m lab.packs.next_action generate --size default` gave all 13 Parquet files byte-identical (same fingerprint);
  only the pack and simulator names in `generator.json` differ. Both trainings and every map number here used the
  regenerated copy.
- UMAP's first 2-D reduction in a process is not always the same: three report runs at the old settings gave 75, 78 and
  76 spots (the last under heavy load), while every later reduction in those processes, and four small probes, agreed
  byte for byte. The clusters were the same every time. The likely cause is exact-duplicate rows (299 of 700 vectors
  repeat another's) whose distances tie at float noise; to measure. This predates the move.
- The pack's `model/gnn.py` keeps an unused helper `_key`; left alone.
