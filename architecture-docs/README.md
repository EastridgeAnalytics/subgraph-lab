# Architecture docs

subgraph-lab enriches a Neo4j graph from a subgraph. It pulls a piece of the graph into Relate, computes on the copy,
shows a person what would change, and pushes back what was learned: new properties, new nodes and new relationships,
each marked with the run that made them.

Read these first, people and agents, before changing code. Each page says what is designed and what runs today.
A code change that makes a page wrong changes the page in the same commit. A judge? Start at the
[root README](../README.md) and [`demo/`](../demo/README.md), then come here for how it works.

Start with the loop, which is the same for any graph: 00, 01, 10, 11, 06 and 07. Then the two domain examples that run
on it: fraud on 02 to 05, on by default, and next best action on 09, on with `LAB_PACKS=fraud,next_action`. 08 is what
was decided and what is open. 88 is the product requirements. 97 is the plan the build ran by. 98 is every number. 99
is the state of the build.

## The loop, for any graph

| Page | What it answers |
|---|---|
| [00 Overview](00-overview.md) | What subgraph-lab is: the loop that enriches a graph from a subgraph, the core, the two worked examples, what holds everywhere, the words we use |
| [01 The round trip](01-the-round-trip.md) | How a subgraph gets from Aura into Relate, and how results get back: pull, stage, review, push, retract, and the write-back engine an example drives with a spec |
| [10 Maps and GNNs](10-maps-and-gnns.md) | The lab's map (UMAP, HDBSCAN, the cluster tree, a spread 2-D picture) and GNN (graph tensors, the encoder, saved weights): what goes in, what comes out, how an example uses them |
| [11 General enrichment](11-general-enrichment.md) | Enrich any Neo4j graph without a GDS plugin: schema discovery, Cypher or search slicing, seven local Python graph algorithms (with optional edge weights), and dynamic prefixed write-back |
| [06 The app and the agent](06-the-app-and-the-agent.md) | The screens, the three-tab switcher, and what an agent can read and do |
| [07 What runs where](07-what-runs-where.md) | The containers, ports, settings and limits |

## The worked examples

| Page | What it answers |
|---|---|
| [02 The slice](02-the-slice.md) | Fraud: how search picks the part of the graph the models work on |
| [03 Models and adapters](03-models-and-adapters.md) | Fraud: how the slice reaches open-source models, and what comes back |
| [04 Risk scores](04-risk-scores.md) | Fraud: factors, account scores, communities and community scores |
| [05 Summaries](05-summaries.md) | Fraud: how a community gets a written reason, and the checks on it |
| [09 Next best action](09-next-best-action.md) | The second worked example, on with `LAB_PACKS=fraud,next_action`: a help agent's conversations mapped, learned from, replayed and written back |

The root README's three pictures are the SVG files in [`diagrams/`](diagrams/), each with a dark twin;
`diagrams/draw.py` writes all six.

## Where the code is

| Step | Code | Page |
|---|---|---|
| The core and the two examples, one picture | `lab/`, `lab/packs/` | [00](00-overview.md) |
| The round trip: pull, stage, dry run, delta, push, retract | `lab/roundtrip/` (generic), `lab/packs/fraud/roundtrip/` (the payments shapes) | [01](01-the-round-trip.md) |
| The write-back engine, driven by a spec | `lab/writeback/` | [01](01-the-round-trip.md) |
| Maps and GNNs: the Node2Vec loop, UMAP, HDBSCAN, the cluster tree, a heterogeneous GraphSAGE | `lab/mapping/`, `lab/gnn/` | [10](10-maps-and-gnns.md) |
| General enrichment for any Neo4j schema: slice, seven GDS algorithms, dynamic `WritebackSpec`, routes | `lab/enrichment/`, `app/src/screens/Enrichment.tsx` | [11](11-general-enrichment.md) |
| The demo bank, with planted rings | `lab/packs/fraud/generator/` | [07](07-what-runs-where.md) |
| First pass and the slice: embeddings, summaries, indexes, search | `lab/packs/fraud/slice/`, `lab/packs/fraud/roundtrip/indexes.py` | [02](02-the-slice.md) |
| Adapters and examples: table, PyG, TGB events, NetworkX, series | `lab/adapters/`, `lab/packs/fraud/adapters/`, `examples/` | [03](03-models-and-adapters.md) |
| Factors, policy, account and community scores, alerts | `lab/packs/fraud/factors/`, `lab/packs/fraud/scoring/` | [04](04-risk-scores.md) |
| Evidence and summaries | `lab/packs/fraud/summaries/` | [05](05-summaries.md) |
| The API, the tools and the screens | `lab/api/`, `lab/packs/*/api/`, `app/src/screens/` | [06](06-the-app-and-the-agent.md) |
| One fraud run, pull to push | `lab/packs/fraud/pipeline.py` on the core's `lab/pipeline.py` | [00](00-overview.md) |
| The next-action example: simulator, map, recommender, replay, write-back, screen | `lab/packs/next_action/` | [09](09-next-best-action.md) |

Tests are in `tests/`, one file per piece; each code folder has a README.

## How it was built

| Page | What it answers |
|---|---|
| [97 Development plan](97-development-plan.md) | The waves, the director and the builders, how the work ran |
| [Reviews](reviews/) | Each wave's report, the Relate 1.0.1, 1.1.0 and 1.6.0 checks, and the director's review of the whole codebase |
| [Video](video.md) | The two-minute shot list: the fraud minute in four beats with its clicks and Cypher, then the next-action minute's |

## Evidence and scope

| Page | What it answers |
|---|---|
| [98 Measured](98-measured.md) | Every number, measured on one machine, each tied to its record in `measured/` |
| [99 Build status](99-build-status.md) | What is built, partly built and not; the roadmap |
| [88 Product requirements](88-product-requirements.md) | MVP 1.0: requirements, acceptance tests, scope |
| [08 Decisions](08-decisions.md) | Settled and open |

Relate's own documentation is the source for every `relate` command and Cypher feature on these pages:
[relatedb.ai/docs](https://relatedb.ai/docs/). Where a page says "from the docs", it means that. Where it says
"to measure", nobody has measured it yet.
