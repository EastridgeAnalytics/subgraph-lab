# 03 · Models and adapters

Models learn from the subgraph, and what they learn comes back as one table with a key column. This page is the fraud
example's models. The lab turns the slice into the formats the open-source libraries expect, runs their own examples,
and takes back one table. The lab's core also has model code of its own since decisions 81
and 86: the Node2Vec loop the first pass runs, the map and a GNN encoder, on [10](10-maps-and-gnns.md).

```mermaid
flowchart LR
  store[("Relate store<br/>the slice")]
  arrow["Arrow table<br/>pandas · Polars · DuckDB"]
  pyg["PyG Data<br/>and TemporalData in the TGB layout"]
  nx["NetworkX graph"]
  series["Nixtla long format<br/>one series per account"]
  m1["TGN<br/>PyG's example"]
  m2["Node2Vec, GraphSAGE, LPFormer<br/>PyG's examples"]
  m3["Louvain, cycles, components<br/>NetworkX"]
  m4["statsforecast<br/>the velocity factor"]
  table["One table back<br/>a key column plus risk_* columns"]
  store --> arrow
  store --> pyg
  store --> nx
  store --> series
  pyg --> m1
  pyg --> m2
  nx --> m3
  series --> m4
  m1 --> table
  m2 --> table
  m3 --> table
  m4 --> table
  table -->|"lab.stage(df)"| store
```

- **Three formats out: a table, a PyTorch Geometric object, a NetworkX graph. One format in: a table with a key column.**
- **An example is the library's own example with a few lines changed at the end: `lab.stage(df)`, then `lab.push()`.**
- **Each example is under 100 lines and has a test on the seed data.**

## The adapters

| Adapter | Gives | Used by |
|---|---|---|
| none | An Arrow table. Relate returns Arrow, so pandas, Polars and DuckDB read it directly | Anything tabular |
| `to_pyg()` | An undirected graph for PyG: the edge index and the node count, accounts first. No features unless asked: `features=True` adds nine structural numbers per node (its label, its degree and, for an account, its payment counts and amounts) | Node2Vec, GraphSAGE, and LPFormer with the features |
| `to_temporal()` | A PyG `TemporalData` object, the same `src, dst, t, msg` arrays the Temporal Graph Benchmark uses | TGN, and any model on the TGB leaderboard |
| `to_networkx()` | A NetworkX graph, weighted by relationship kind | Louvain, cycles, connected components |
| `to_series()` | Each account's outflow per period, summed in Polars from the payments, in Nixtla's long format | statsforecast |

## The five examples

| Example | What it produces | Lands as |
|---|---|---|
| TGN | A score per account from timed payment events | The `tgn` risk factor |
| LPFormer | A link-prediction score per account, with up to five accounts it is predicted to link to | The `lpformer` risk factor |
| Node2Vec | An embedding per node | The vector index behind search and "similar accounts" |
| NetworkX communities and cycles | Communities per slice; money cycling inside a group | `RiskCommunity` nodes; an input to the community score |
| statsforecast velocity | Outflow against the account's own forecast | The `velocity_anomaly` risk factor |

**LPFormer joined on 9 December 2026** (decision 91). It is PyG's link-prediction transformer, from the paper
"LPFormer: An Adaptive Graph Transformer for Link Prediction" ([arXiv 2310.11009](https://arxiv.org/abs/2310.11009)),
first posted in October 2023.

- **What it learns.** Which accounts link, from the payments in the slice. It then scores each pair of accounts two
  hops apart that never paid each other.
- **What it writes.** An account's score is the rank of its strongest pair among all the pairs. Only the top tenth
  of the accounts with a pair get a row, and every written score is close to 1, so the factor acts as a flag. The
  evidence names up to five predicted counterparties.
- **It skips a big slice.** Over `LAB_LPFORMER_MAX_ACCOUNTS` accounts, 2,000 as shipped, it builds nothing and the
  Run screen says why. Its time grows faster than the slice ([98](98-measured.md)).
- **A seed repeats a run on one machine.** The host and the image give different scores, as they do for the map
  ([10](10-maps-and-gnns.md)).
- **It did not pick out the planted accounts on the seed** ([98](98-measured.md)). It is here to show a recent PyG
  model running on a Neo4j subgraph and landing in the score.

**TGN has the same size cap since 9 December 2026** (decision 92). Over `LAB_TGN_MAX_ACCOUNTS` accounts, 2,000 as
shipped, it trains nothing and the Run screen says why. Both models stay ticked by default, so a run on a big slice
skips them and a run on a search slice trains them. TGN's time grows with the payments in the slice
([98](98-measured.md)). To train it on a bigger slice, raise the setting ([07](07-what-runs-where.md)).

## The libraries

Licences read on PyPI on 12 November 2026 unless marked.

| Library | Version | Licence | When |
|---|---|---|---|
| PyTorch Geometric | 2.8 | MIT | MVP |
| Temporal Graph Benchmark (`py-tgb`) | 2.3 | No licence field on PyPI. Read the repo's LICENSE before the name goes in a README | MVP, as a layout |
| Nixtla statsforecast | 2.1 | Apache 2.0 | MVP |
| NetworkX | 3.7 | BSD 3-clause | MVP |
| Polars, DuckDB, pandas | | To confirm on PyPI | MVP |
| PyTorch Geometric Temporal | 0.56 | MIT. Last release July 2025, so pin it | Later, `to_signal()` |
| DGL | 2.2 | Apache 2.0 | Later, `to_dgl()` |
| Neo4j GDS Python client | | To confirm | Later, a second pull and push route where GDS or Aura Graph Analytics exist |

NetworkX does the community work. igraph and leidenalg are GPL and stay out of the image.

The README's counts are of PyTorch Geometric 2.8.1 as the lab installs it, counted on 8 December 2026 from the
package's own lists.

| Count | How it is counted |
|---|---|
| 33 models | The 44 classes in `torch_geometric.nn.models`, less 11 that are building blocks or carry no network of their own: `MLP`, `JumpingKnowledge`, `HeteroJumpingKnowledge`, `MetaLayer`, `DeepGCNLayer`, `InnerProductDecoder`, `GroupAddRev`, `MaskLabel`, `GPSENodeEncoder`, `LabelPropagation`, `CorrectAndSmooth` |
| 65 layers | The 67 names in `torch_geometric.nn.conv`, less the `MessagePassing` base class and the `HeteroConv` wrapper. Convolution layers only: pooling, normalisation and aggregation are not counted |
| 4 the lab runs | TGN, LPFormer and Node2Vec in the fraud example, and a heterogeneous GraphSAGE in the core encoder ([10](10-maps-and-gnns.md)), which the next-best-action example trains |

## What NOT to expect

- No training loop of our own in these examples. Node2Vec's is PyG's example's loop, kept in the core
  (`lab/mapping/embed.py`) so the map uses the same one; the TGN example trains the way PyG's example trains, on CPU by
  default. The LPFormer example trains the way PyG's does, on CPU only and for far fewer epochs; its docstring lists
  every setting that differs.
- No relationships from LPFormer. Its predicted links go back as evidence on a score: on an alert and on a
  community, and nowhere on an account that did not alert. Nothing is drawn between two accounts.
- No accuracy claim on real fraud. The demo data is synthetic, and the measured page reports precision and recall
  on it, whatever they turn out to be.
- No GPU unless the `gpu` compose profile is on.

## Where it lives

`lab/adapters/tabular.py` for the table adapter, `lab/packs/fraud/adapters/` for the other four, `examples/` for the five
examples, `lab/mapping/embed.py` for the Node2Vec loop the Node2Vec example runs.
