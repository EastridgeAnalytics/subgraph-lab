# 10 · Maps and GNNs

Two capabilities sit in the lab's core beside the round trip. A map turns one vector per node into clusters, a cluster
tree and a 2-D picture a person can read. A GNN turns a slice into PyTorch Geometric tensors, encodes every node with a
heterogeneous GraphSAGE, and saves the weights under a content hash. Both live in `lab/`, take every number as an
argument, read no setting and name no example. An example is a folder under `lab/packs/`: it builds the vectors a map
reads, or the head a GNN feeds, and describes what comes back. The next-best-action pack ([09](09-next-best-action.md))
uses both. A test holds the line: nothing under `lab/mapping/` or `lab/gnn/` imports a pack or a model example, or names one.

```mermaid
flowchart LR
  vec["One vector per node<br/>(the example builds it)"]
  r5["UMAP to a few dimensions"]
  r2["UMAP to 2"]
  hdb["HDBSCAN<br/>headline clusters"]
  tree["Cluster tree<br/>root · headline · finer"]
  xy["Scale to 2000<br/>fan out close points"]
  out[("map_points · map_tree")]
  vec --> r5 --> hdb --> tree --> out
  vec --> r2 --> xy --> out
```

## Maps

`lab.mapping.pipeline.map_points(ids, vectors, run_id=..., ...)` is the one entry point. In: unique ids, one vector
per id, the run id (it goes into the tree's keys only) and the numbers below. Out: a `MapResult` with the ids, both
reductions, the final 2-D positions, the headline labels with their probabilities, and the tree. Seeded throughout: the
same input gives the same map on one machine.

| Step | Module | What happens | Numbers it takes |
|---|---|---|---|
| Reduce | `reduce.py` | UMAP to `components` dimensions; the clusters come from this one | `components`, `neighbors`, `min_dist`, `seed` |
| Picture | `reduce.py` | A separate UMAP to 2, with its own spacing | `xy_min_dist`, `xy_spread` |
| Cluster | `cluster.py` | One `sklearn.cluster.HDBSCAN` fit, `allow_single_cluster=False`; label -1 is noise | `min_cluster_size`, `min_samples` |
| Lay out | `layout.py` | Centre on 0, scale the longer side to `span` (2000), fan out points still closer than `spread_radius`, scale again when anything moved | `span`, `spread_radius` |
| Tree | `tree.py` | The same fit condensed again at a finer minimum, three tiers kept | `fine_min_cluster_size` |

`embed.py` is the step before, for an example that wants its vectors from the graph's shape: Node2Vec over any
heterogeneous graph made homogeneous, through the lab's one Node2Vec loop, `embed`, which lives here
(`examples/node2vec` runs it on a slice; decision 86). It reads edges only, so no node property reaches the vectors.

### The cluster tree

HDBSCAN keeps a single-linkage tree of the rows. `tree.build_tree` condenses it again with scikit-learn's
`_condense_tree` at `fine = max(2, min(fine_min_cluster_size, min_cluster_size, rows))`. A condensed row with more than
one point gives a node's parent; a row of one point gives that point's home node. A node's full membership is its own
points and its children's. The finer tree is deep (13 levels at seed 42), so three tiers are kept and a hierarchical
layout shows a tree, not a long chain:

| Level | Nodes | Parent |
|---|---|---|
| 0 | The root: every row | none |
| 1 | The headline clusters: the node whose full membership is exactly one headline label's rows | the root |
| 2 | The leaves of the finer tree, the nodes with no cluster children | the nearest headline ancestor, else the root |

A headline node that is itself a leaf has no level-2 child. Each row attaches to the deepest kept node that holds it:
a level-2 leaf, else its headline cluster, else the root. Headline noise has label -1 and no headline key, and still
attaches to a level-2 leaf when one holds it. So every row has exactly one node above it.

Every kept node has a short name (`tree.node_names`), so a screen or Bloom can caption it: the root is `All`; a headline
cluster is `Cluster N`, N its label; a level-2 node under headline N is `Cluster N.k`; a level-2 node directly under the
root, whose rows are all headline noise, is `Noise cluster k`. k counts from 1 among siblings, the largest first, then
by lowest row, so the same map gives the same names in every run. A key is no part of the order, because it carries
the run id.

A node's key is sha1(run id | lowest member key of its full membership | size). The run id and lowest member alone,
`lab.common.ids.group_key`, give a parent and its child the same key whenever they share their lowest member. Lambda
values are never kept: duplicate rows sit at distance 0 and their lambda is infinite.

`_condense_tree` and `_single_linkage_tree_` are scikit-learn internals, which is why decision 74 pins scikit-learn 1.9.
`tests/core/test_mapping_tree.py` fails loudly when either goes or changes its row fields (`parent`, `child`, `value`,
`cluster_size`; `left_node`, `right_node`, `value`, `cluster_size`). If either is missing at run time, or a headline label
is no exact node of the finer tree, the tiers come from two public fits instead (headline at `min_cluster_size`, finer at
`fine`, the same `min_samples`), and the log says so. Their clusters are nested or disjoint; a finer cluster that
straddles a headline one is left out. Fewer than 2 rows, or fewer than `min_cluster_size`: the root only.

### The spread

UMAP puts near-identical rows on one spot, and Bloom would draw them on top of each other. Two things pull them apart, both on
the picture only, so the clusters do not move. A larger `xy_min_dist` and `xy_spread` on the 2-D UMAP spread the
layout out. Then `layout.spread` takes every set of points still closer than `spread_radius` to one another (directly or
through a chain) and lays it out again on a golden-angle spiral around the set's mean, members in key order, the nearest
two exactly `spread_radius` apart. A set that then comes within the radius of another merges with it and is laid out
again, whole. The rounds end because every round that finds a close pair merges two sets. The result is deterministic
and follows the keys, not the row order.

### The two tables

`MapResult.points_frame()` and `MapResult.tree_frame()` are the generic columns of the two files an example writes into
its run's artifacts, for the write-back to read.

| File | One row per | Columns |
|---|---|---|
| `map_points.parquet` | mapped node | `member_key`, `x`, `y` (scaled and spread), `cluster` (-1 for noise), `cluster_key` (the headline node's key, or null), `leaf_key` (the node it attaches to), `prob` |
| `map_tree.parquet` | kept tree node | `cluster_key`, `parent_key` (null for the root), `level`, `headline`, `label` (null off level 1), `name` (below), `size` (full membership), `x` and `y` (its centroid), `member_keys` (the rows attached to it directly), then the example's own summary columns |

## GNNs

| Module | What it does |
|---|---|
| `lab/gnn/graph.py` | `to_hetero(nodes, rels, key_of=..., features=...)`: one Polars frame per label, one per relationship type (`start`, `end` hold the end keys), the key column of each label and the caller's feature function, as a `HeteroData` and the keys per label (`HeteroGraph`). Labels and edge types go in the caller's order. A relationship to a node that is not there is left out |
| `lab/gnn/encoder.py` | `HeteroEncoder`: a projection per label, a learned vector per node for the labels named in `learned`, then `layers` rounds of a `HeteroConv` with one `SAGEConv` per edge type, averaged, residual. `encode(x_dict, edge_index_dict)` gives every label a `hidden`-wide vector. Zero layers is the plain projection, the baseline that says what the graph adds |
| `lab/gnn/checkpoint.py` | `save`, `read` and `weights_hash`: the state dict and its metadata in one file, the metadata and the hash as JSON beside it; a file that no longer hashes to its recorded hash is refused |

The encoder creates its modules in a fixed order: projections, learned vectors, convolutions. A model that builds the
encoder first and its head after draws the same initial weights from the same seed as one that made the same modules
inline. Tensor names are part of the hash, so the same weights inside a model that moved its encoder hash differently.

## How an example uses them

The next-best-action pack ([09](09-next-best-action.md)) keeps what is its own and calls the core for the rest.

| The pack's part | The core's part |
|---|---|
| `mapping/pool.py`: one vector per conversation, never its outcome | `lab.mapping.embed` (Node2Vec), `lab.mapping.pipeline.map_points` |
| `mapping/summarize.py`: a sentence and the numbers for every kept tree node, over its full membership; the root reads "All N conversations" | `MapResult.tree_frame()`, which it extends |
| `mapping/pipeline.py`: writes `map_points.parquet` and `map_tree.parquet`; `writeback/tables.py` stages them as `map_*` on every conversation and a `MapCluster` per tree node with `SPLITS_INTO` and `HAS_MEMBER` | `MapResult.points_frame()`, the write-back engine (`lab/writeback`) |
| `graphdata/hetero.py`: which conversations, which features, never an outcome-like column | `lab.gnn.graph.to_hetero` |
| `model/gnn.py`: the head, the kept context, the departure price | `lab.gnn.encoder.HeteroEncoder` with the catalogue labels learned |
| `model/checkpoint.py`: the file names, the model built from its configuration | `lab.gnn.checkpoint` |

## The core API

| Module | Name | What it is |
|---|---|---|
| `lab.mapping.pipeline` | `map_points` | The whole map of one set of vectors |
| | `MapResult` | Ids, both reductions, positions, clusters, tree; `cluster_keys()`, `points_frame()`, `tree_frame()` |
| | `POINTS_FILE`, `TREE_FILE` | `map_points.parquet`, `map_tree.parquet` |
| | `POINTS_SCHEMA`, `TREE_SCHEMA` | The two tables' generic columns and types |
| `lab.mapping.reduce` | `reduce` | One seeded UMAP; `spread` 1.0 is UMAP's default. The fit holds `lab.common.NUMBA_LOCK` (decision 91) |
| `lab.mapping.cluster` | `Clusters`, `cluster` | Labels, probabilities and the fitted model, from one HDBSCAN fit |
| `lab.mapping.tree` | `build_tree` | The three-tier tree from the same fit |
| | `MapTree`, `TreeNode` | The kept nodes, each row's node, how the tree was built, the finer tree's size |
| | `node_key`, `fine_size` | The key of a node; the finer minimum |
| | `node_names`, `MapTree.names()` | Each kept node's short name: `All`, `Cluster N`, `Cluster N.k`, `Noise cluster k` |
| | `ROOT`, `HEADLINE`, `FINER` | The levels, 0, 1 and 2 |
| | `CONDENSED`, `TWO_FITS`, `ROOT_ONLY`, `EMPTY` | How a tree was built |
| | `CONDENSED_FIELDS`, `LINKAGE_FIELDS` | The internal row fields the tree reads |
| `lab.mapping.layout` | `MAP_SPAN`, `scale_xy` | 2000; centre and scale a picture |
| | `spread`, `spiral` | The fan-out; a golden-angle spiral with a given spacing |
| `lab.mapping.embed` | `embed`, `EPOCHS` | The lab's one Node2Vec training loop, on anything with an edge index and a node count; its default epochs |
| | `node_embeddings`, `homogeneous_edges` | Node2Vec over a `HeteroGraph`; its edges in one index space |
| `lab.gnn.graph` | `to_hetero`, `HeteroGraph`, `constant_features` | Frames to `HeteroData`; the result; one feature of 1.0 per node |
| `lab.gnn.encoder` | `HeteroEncoder` | The encoder, `encode(x_dict, edge_index_dict)` |
| `lab.gnn.checkpoint` | `save`, `read`, `weights_hash` | Weights with their hash |

## Measured

On data seed 42 (`default`, 700 conversations), one machine, 6 December 2026, with
`uv run python tools/next_action_map_report.py --frames <folder> --spread-sweep ...`. 299 of the 700 conversation vectors
repeat another's exactly, which is why the old picture stacked.

**The tree.** 45 nodes kept: the root, the 11 headline clusters and 33 finer leaves. All 11 headline clusters are exact
nodes of the finer tree, which scikit-learn condensed at 10 into 69 nodes, 13 levels deep, with 35 leaves. The headline
clusters are the ones [09](09-next-best-action.md) reports: the same 11, no noise, the same table.

**The spread.** Spots: a point joins the first spot whose first point is within 12 units, else starts one, so 700 spots
would mean every conversation alone. Agreement: of each clustered conversation's 10 nearest neighbours on the picture,
the share in its cluster, and of each conversation's, the share with its planted pattern.

| 2-D min_dist, spread, fan-out radius | Spots | Biggest | Median nearest | Nearer than 5 | Closest pair | Same cluster | Same pattern |
|---|---|---|---|---|---|---|---|
| 0.1, 1, none (before) | 75 | 36 | 0.6 | 98.7% | 0.01 | 99.17% | 96.19% |
| 0.1, 1, 6 | 179 | 10 | 6.4 | 0% | 5.93 | 98.93% | 96.01% |
| 0.25, 1, 6 | 182 | 10 | 6.4 | 0% | 5.94 | 98.89% | 96.10% |
| 0.5, 1, none | 191 | 12 | 3.6 | 71.1% | 0.18 | 99.01% | 96.13% |
| 0.5, 1, 6 | 200 | 10 | 6.4 | 0% | 5.99 | 98.96% | 95.91% |
| 0.4, 1.5, 6 | 180 | 10 | 6.4 | 0% | 5.95 | 99.00% | 95.49% |
| **0.5, 1.5, 6 (the default)** | **178** | **10** | **6.4** | **0%** | **5.96** | **99.09%** | **95.74%** |
| 0.6, 1.5, 6 | 191 | 10 | 6.5 | 0% | 5.98 | 98.77% | 95.41% |
| 0.5, 1.5, 7 | 230 | 6 | 7.5 | 0% | 6.94 | 99.09% | 95.43% |
| 0.5, 2, 6 | 178 | 10 | 6.4 | 0% | 5.96 | 98.69% | 95.79% |
| 0.7, 1, 6 | 300 | 10 | 6.5 | 0% | 6.00 | 98.93% | 96.16% |
| 0.99, 2, 6 | 287 | 10 | 6.5 | 0% | 6.01 | 98.90% | 96.33% |

The default is the only setting measured that leaves no two conversations within 5 units and keeps the cluster agreement
at or above 99%. Radius 7 keeps the same agreement and spreads further, at a lower pattern agreement. The cost against
before: 0.45 points of pattern agreement. A spot of 10 is now density, not stacking: at a spacing of 6, ten points fit
within 12 units. Three report runs with these defaults gave identical numbers.

**The encoder move.** `python -m lab.packs.next_action train --frames <folder> --evaluate` on seed 42, before and after
the encoder moved into the core (runs `run-20261206T203843Z-7299a8` and `run-20261206T205912Z-63d97d`): all 176 tensors
of the GNN and all 38 of the no-graph baseline equal, the same loss in every epoch, and an evaluation that differs only
in run id, hashes and seconds. The hashes moved with the tensor names: the GNN's from `cb3067c5a8b480c6` to
`7b4d49db7fb105c5`, the baseline's from `b998fd8f73e50214` to `ac0fb78222a5f91b`.

## Reproducibility

Seeded throughout, so the same input gives the same map and the same weights on the same machine: two runs on the
Windows host gave the same 45 tree nodes and the same model hash. Not across platforms. Inside the lab's Linux image
(Docker Desktop on the same host) the same seeds give another map and another model. Where the two part, measured on
7 December 2026 by running each step on both from one set of seed-42 frames (the image's own frames are byte for byte
the host's):

| Step | Host and image | What it means |
|---|---|---|
| The frames, the graph read back from Relate, the edges Node2Vec walks | Identical | The data is the same |
| torch's first random numbers after the seed | Identical | The seed is the same |
| Node2Vec's vectors | Differ, by at most 2.3e-6 | The first difference: float rounding in the training, not other walks |
| The pooled conversation vectors | Differ, by at most 1.5e-7 | Carried through |
| UMAP to 5 dimensions | Different layouts. Given the host's exact vectors, the image's UMAP still lands up to 33.5 away | UMAP turns rounding into another layout |
| HDBSCAN | Given the host's exact 5-D points, the image gives the host's labels exactly | Not a source |
| The GNN's initial weights after the seed | 19 of 176 tensors differ, by at most 6e-8; torch's own `normal_` on 64 values differs by the same, on 8 values not at all | The model's first difference |
| The GNN's training | Same training set; the loss agrees to six places for two epochs; the final weights differ | Training carries it to another model |

The library versions are the same on both (numpy 2.5.4, torch 2.12.1, umap-learn 0.6.0, scikit-learn 1.9.1, numba
0.68.1, pynndescent 0.8.0). Why the rounding differs (vector instructions, a math library, thread order) is not
measured, and nothing here tries to make the two equal. So a number on [09](09-next-best-action.md) says which machine
made it, and the image's numbers stand beside the host's.

## What is not built or not proven

- The next-best-action pack uses all of them. The fraud example uses one. Its first pass runs the Node2Vec loop
  through `examples/node2vec`.
- Nobody has opened the tree or the spread picture in Bloom.
- UMAP's first 2-D reduction in a process is not always the same at the old settings: three report runs gave 75, 78
  and 76 spots, while every later reduction in those runs, and four small probes, agreed byte for byte, and the clusters
  never moved. With the new defaults three runs agreed. The likely cause is the exact duplicates, whose distances tie at
  float noise; it is to measure.
- The two-fits route is tested on synthetic data, never needed on real data so far.
