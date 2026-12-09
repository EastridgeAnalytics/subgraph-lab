# 00 · Overview

subgraph-lab enriches a Neo4j graph from a subgraph. It pulls a piece of the graph into Relate, computes on the copy
with the lab's core capabilities, shows a person the dry run, pushes the results back after they confirm, and can take
a run back out by its id. The core names no use case. Two worked examples sit on it, each a folder under `lab/packs/`:

- **Fraud** (`lab/packs/fraud/`, on by default, the main path for judges). A demo bank: it finds the part of the graph
  that matters with hybrid search, scores accounts and the communities they form, writes a checked summary of why a
  community could be risky, and pushes the results back. Pages 01 to 06.
- **Next action** (`lab/packs/next_action/`, on with `LAB_PACKS=fraud,next_action`). Simulated help-desk
  conversations: a map of them with a cluster tree, a GNN that recommends the next action, its replayed path on
  held-out conversations, all written back after a person confirms. Page [09](09-next-best-action.md).

## The core and the examples

```mermaid
flowchart LR
  master[("Master graph<br/>Neo4j Aura, or the bundled Neo4j")]
  store[("Relate store<br/>one fresh store per run")]
  subgraph core["The core · lab/"]
    rt["Round trip<br/>pull · stage · dry run · push · retract"]
    wb["Write-back engine<br/>driven by a spec"]
    maps["Maps<br/>UMAP · HDBSCAN · cluster tree"]
    gnn["GNNs<br/>heterogeneous GraphSAGE"]
  end
  subgraph packs["Worked examples · lab/packs/"]
    fraud["fraud<br/>accounts and payments"]
    na["next_action<br/>support conversations"]
  end
  person["A person confirms"]
  master -->|relate pull| store
  store --> packs
  packs --> maps
  packs --> gnn
  packs --> rt
  packs --> wb
  rt -->|"relate push --dry-run"| person
  wb -->|"relate push --dry-run"| person
  person -->|relate push| master
```

| Core capability | Where | Page | Used by |
|---|---|---|---|
| The round trip: a fresh store and `relate pull`, the loader, the checks on a staged table, the dry run, the ledger, the push, the Bolt fallback | `lab/roundtrip/` | [01](01-the-round-trip.md) | both |
| The write-back engine: stage, review, a person's push with the run marker last, resume, retract, all from a spec | `lab/writeback/` | [01](01-the-round-trip.md) | next action |
| Maps: the Node2Vec loop, UMAP, one HDBSCAN fit, a three-tier cluster tree with names, a spread 2-D picture | `lab/mapping/` | [10](10-maps-and-gnns.md) | next action; the fraud example's first pass uses the Node2Vec loop |
| GNNs: frames to `HeteroData`, a heterogeneous GraphSAGE encoder, weights saved under a content hash | `lab/gnn/` | [10](10-maps-and-gnns.md) | next action |
| The API, the MCP server, the app shell, the run folder and step loop | `lab/api/`, `lab/runs.py`, `lab/pipeline.py`, `app/` | [06](06-the-app-and-the-agent.md) | both |

## The loop: enrich a graph from a subgraph

The same six steps, whatever the graph holds.

1. **Pull.** `relate pull` copies a subgraph from the master graph into a fresh Relate store. The example says which
   subgraph.
2. **Compute.** Models and rules run on the copy. The core brings maps and GNNs ([10](10-maps-and-gnns.md)). An example
   brings its own, or open-source libraries through an adapter.
3. **Stage.** What was learned goes into a second store, the push store, as tables with a key column. It holds keys and
   results only.
4. **Review.** `relate push --dry-run` prints the plan, and the lab adds what would be new or changed on the master
   graph. A person reads both.
5. **Push.** After one confirm, `relate push` merges on keys. The run marker goes last, so a run that has one landed
   whole.
6. **Retract.** A run comes back out by its id. Nothing else is touched.

A run adds three kinds of thing to the master graph, and a marker. The write-back engine takes them as a spec
([01](01-the-round-trip.md), "The write-back engine"); the fraud example writes the same kinds through its own round
trip.

| What a run adds | On the master graph | In the fraud example | In next best action |
|---|---|---|---|
| Properties on nodes that were already there | Under one prefix, with the run id and the time | `risk_*` on accounts | `map_x`, `map_y` and `map_cluster` on conversations |
| Nodes the example owns | A label of its own, with a key | `Alert`, `RiskCommunity` | `MapCluster`, `ReplayStep` |
| Relationships | Between two keyed nodes | `ALERT_ON`, `IN_COMMUNITY` | `HAS_MEMBER`, `RECOMMENDED` |
| A run marker | One node per run, pushed last | `LabRun` | `NextActionRun` |

An example supplies three things: which subgraph to pull, what to compute on it, and what to write back.

## The fraud example's picture

```mermaid
flowchart LR
  master[("Master graph<br/>Neo4j Aura, or the bundled Neo4j")]

  subgraph lab["The lab · one container"]
    store[("Relate store<br/>one fresh store per run")]
    slice["Slice<br/>labels and window · Cypher · search plus hops"]
    adapters["Adapters<br/>table · PyG · NetworkX"]
    models["Open-source models<br/>TGN · LPFormer · Node2Vec · Louvain · forecasts"]
    scores["Scores<br/>factors · accounts · communities"]
    summaries["Summaries<br/>from checked evidence"]
    stage["Stage<br/>risk_* under a run id"]
    review["Review<br/>dry run plus delta · one confirm"]
    api["API and MCP tools<br/>port 8000"]
  end

  app["The app<br/>seven screens"]
  agent["An agent<br/>Relate's skill and MCP server"]

  master -->|relate pull| store
  store --> slice --> adapters --> models --> scores --> summaries --> stage --> review
  review -->|"relate push, from the push store"| master
  stage --> pstore[("Push store<br/>keys and results only")]
  app --> api
  agent -->|acts through| api
  agent -->|reads, read-only| store
```

## The fraud example's loop

1. **Pull.** `relate pull` copies whatever a Cypher query returns from Aura into a fresh Relate store.
2. **Find.** Hybrid search picks the starting accounts. A few hops pick up what is connected. That is the slice.
3. **Hand off.** An adapter turns the slice into a table, a PyTorch Geometric object or a NetworkX graph.
4. **Score.** Rules, forecasts and a model each produce risk factors. A policy file combines them into an account
   score. Communities form inside the slice and get their own score.
5. **Explain.** The top communities get a short summary of why they could be risky, written from an evidence
   object that was checked first.
6. **Review.** `relate push --dry-run` prints the plan. The lab adds the delta. A person confirms.
7. **Push.** `relate push` merges on keys, in batches, and creates the new nodes. Then the next slice.

The next-action example's run is the same shape: pull, frames, embed and map, dataset and train, evaluate, recommend,
review, then a person's push ([09](09-next-best-action.md)).

## What holds everywhere

- **Push never deletes.** Retract removes one run's own nodes and scores, by its run id, and nothing else.
- **Nothing reaches the master graph until a person confirms. An agent can ask for the push, and its own confirm
  pushes only when `LAB_PERSON_CONFIRMS` is off.**
- **Every write carries a run id. A re-run replaces its own results and touches nothing else.**
- **Three formats out (a table, a PyTorch Geometric object, a NetworkX graph). One format in (a table with a key column).**
- **Every number in a summary comes from the evidence it was written from.**
- **Nothing leaves the container unless Aura or model credentials are set.**
- **The lab is the only writer to the Relate store. Relate serves it to the app and the agent read-only.**

## What Relate does here

| Relate feature | Where you see it |
|---|---|
| `relate pull` | Run: a slice from Aura into a fresh store |
| `relate push`, dry run first | Review and push |
| Keyed merge that creates nodes | New `Alert` and `RiskCommunity` nodes in Aura; `MapCluster` and `ReplayStep` in the next-action example |
| Hybrid search with rank fusion | Slice by search; "similar accounts" and "communities like this one" on Results |
| Hops after a search | The subgraph around each hit |
| Vector and full-text indexes | Embeddings and summaries, searchable |
| Cypher on the working copy | As-of queries on the Timeline; fan-in and cycle checks |
| `relate serve --read-only=live` | The app and the agent read while the lab writes |
| The skill and the MCP server | The agent reads evidence through `read_cypher` |
| Arrow results, through the cursor's `to_arrow()` | The table adapter |
| `DO_NOT_TRACK=1` | Every container |

Every row was run against Relate 1.0.1 in wave 0 ([review](reviews/wave-0-relate-1.0.1.md)), again on 1.1.0
([review](reviews/relate-1.1.0.md)) and on 1.6.0 ([review](reviews/relate-1.6.0.md)), the version the lab pins.

## Words we use

| Word | Means |
|---|---|
| master graph | The full graph in Aura or Neo4j, the system of record. The lab reads slices from it and writes results back to it |
| slice | The subgraph one run works on. In the fraud example it is picked by labels and a window, by Cypher, or by search: the hits and the accounts `h` steps from them, one by default |
| enrich | Add to the master graph what a run learned: properties on nodes already there, nodes and relationships of the example's own, and a run marker |
| Relate | Neo4j's embedded graph database. It runs inside the lab, speaks Cypher, holds the slice, and pulls from and pushes to Neo4j |
| hybrid search | A vector search and a full-text search run together, their results merged into one ranked list |
| rank fusion | The merge: each hit scores 1 / (60 + its rank) in each list, and the scores add up |
| dry run | `relate push` printing what it would write, without contacting Aura |
| risk factor | One reason an account could be risky, scored 0 to 1, with its evidence. A rule, a forecast or a model produces it |
| community | A group of accounts more tightly linked to each other than to the rest of the slice, by payments or shared identifiers |
| disposition | The reviewer's decision on an account or community: confirmed, false positive, needs more |
| run id | The id stamped on every write from one run |
| recipe | A saved setup of one loop: the slice, the models and factors, what to write back |
| adapter | The few lines that turn the slice into the format a library expects |
| core | Everything under `lab/` but `lab/packs/`: the parts any use case shares. It imports no example |
| worked example, pack | One use case on the core, in its own folder under `lab/packs/`, switched on by `LAB_PACKS` |
| map | One vector per node reduced with UMAP, clustered with HDBSCAN, and drawn in 2-D at `map_x` and `map_y` |
| cluster tree | The root, the headline clusters and the finer clusters under them, each a `MapCluster` with a short name |
