# subgraph-lab

Pull a subgraph out of Neo4j into Relate, run machine learning on the copy, review what would change, and push the
results back. Built with Relate by Neo4j.

Read **[subgraph-lab in plain English](https://eastridgeanalytics.github.io/subgraph-lab/about.html)** first: what Relate is, why we built on it, and the two
examples, fraud and next best action.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="architecture-docs/diagrams/round-trip-dark.svg">
  <img alt="The round trip: a subgraph is pulled from Neo4j into a Relate store, graph models run on the copy, a person reviews the dry run and confirms, and the results are pushed back to Neo4j" src="architecture-docs/diagrams/round-trip.svg" width="820">
</picture>

## Try it

```
git clone https://github.com/EastridgeAnalytics/subgraph-lab
cd subgraph-lab
cp .env.example .env
docker compose --profile local up --build
```

Open `http://localhost:8000`, then click Connect, Slice, Run, and Review and push. For a three-minute first run,
set Since to 20 October 2026 on Slice. TGN and LPFormer can stay ticked: over 2,000 accounts each skips itself and
says so. Slice by search to see both train; there the model step took a minute. To train TGN on the whole graph,
raise `LAB_TGN_MAX_ACCOUNTS` in `.env`. There the model step alone took 16 minutes in one run and was still going
at 27 in another.

It needs Docker and 5.3 GB of disk. The first build took 14 minutes on a busy laptop. After it, a clean start to a
reviewed push took about three. [Ports, settings and running against Aura](architecture-docs/07-what-runs-where.md).

It runs without an API key: a template writes the summaries. To have Claude write them, set `ANTHROPIC_API_KEY` in
`.env`. The provider is Anthropic and the model is `claude-sonnet-5-5` (`LAB_MODEL`).

## What it does

1. **Pull.** `relate pull` copies the subgraph you choose into a fresh Relate store.
2. **Compute.** Graph data science runs on the copy: community detection, graph neural networks (GraphSAGE, a
   temporal graph network and LPFormer), and maps from UMAP and HDBSCAN.
3. **Review.** A dry run lists every change before anything is written.
4. **Push.** A person confirms, and the results go back to Neo4j.

Today the lab runs four PyTorch Geometric models on your Neo4j subgraph, to include a temporal graph network and
LPFormer, a link-prediction transformer. PyG's current release has
[33 models and 65 layers](architecture-docs/03-models-and-adapters.md#the-libraries).

The models work on connected context: each node comes with its relationships, as one subgraph. Every write carries
the run's id, so a run can be taken back out.

## The examples

**General enrichment** works on any Neo4j schema out of the box (`http://localhost:8000/enrichment`). Paste a Cypher
query or run a search, pull the subgraph into a local Relate store, run seven Python graph algorithms (PageRank and
Louvain with optional numeric edge weights, betweenness, connected components, degree, triangles, and Node2Vec
embeddings), review the dry run, and write prefixed `gds_*` properties back to Neo4j.
[How general enrichment works](architecture-docs/11-general-enrichment.md).

**Fraud detection** is on by default. A synthetic bank of 10,000 accounts holds 60 planted fraud rings and 60 honest
look-alike groups. The lab scores the communities the accounts form, and writes an explanation an analyst can
check. The rings are planted to be found, so this shows the loop working, no more.
[Follow one ring from the graph to a reviewed push](demo/README.md).

<img alt="Planted mule ring R0006 as the lab found it: five accounts on one device and one address, paying each other in loops" src="demo/img/graph.png" width="600">

**Next action** is one more command. The lab maps simulated help-desk conversations into clusters, and a graph
neural network recommends the agent's next action. On this simulated data a lookup table does as well as the model.
[What you are looking at](demo/next-action/README.md).

```
docker compose -f compose.yaml -f compose.next-action.yaml --profile local up --build
```

Then open `http://localhost:8000/next-action` and press **Start a run**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="architecture-docs/diagrams/before-after-dark.svg">
  <img alt="Before and after a push. Before: the graph as loaded. After: the same graph with what the lab wrote back, the scores, alerts and communities for fraud, and the cluster tree and replayed paths for next action" src="architecture-docs/diagrams/before-after.svg" width="820">
</picture>

## How it uses Relate

- **Mode.** Directory: a fresh store for each run. The demo run is also one file, made by `relate clone`.
- **Why this mode.** `relate pull` fills an empty store, so each run starts clean. The app and the agent read it
  live while the lab writes.
- **What the graph models.** Accounts, what they share, and the payments between them, then the scores, alerts and
  communities a run adds. In next action: conversations and their turns, then the cluster tree and the recommended
  actions.
- **Where the data lives.** [`demo/store.rl`](demo/README.md#inspect-it-yourself) in this repo. Your own runs are in
  `data/runs/<run id>/store`.

| Relate feature | What the lab does with it | Where |
|---|---|---|
| `relate pull` | Copies the slice into the run's store | `lab/roundtrip/pull.py` |
| `relate-db` in Python | Loads results in batches | `lab/common/store.py` |
| Vector and full-text indexes | Rebuilt after every pull | `lab/packs/fraud/roundtrip/indexes.py` |
| Hybrid search in one statement | Vector plus full-text, then hops | `lab/packs/fraud/slice/search.py` |
| `relate serve --read-only=live` | Reads while the lab writes | `lab/api/relate_server.py` |
| `relate push --dry-run`, then `relate push` | The plan, then keyed merges | `lab/roundtrip/push.py`, `lab/writeback/` |
| The skill and the MCP server | The agent reads the evidence | `lab/api/mcp_tools.py` |
| `relate clone` | The demo store, as one file | `demo/store.rl` |

Checked against [Relate 1.6.0](architecture-docs/reviews/relate-1.6.0.md), the version the lab pins.

## Agents, and who can push

An agent connected through MCP can run the whole loop and ask for the push. A person reads the same dry run and confirms, in
the app or with one command. One setting turns that off for unattended runs.
[How to connect an agent](architecture-docs/06-the-app-and-the-agent.md#the-agent) ·
[One session, from the agent's own log](demo/agent.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="architecture-docs/diagrams/who-can-push-dark.svg">
  <img alt="Who can push: an agent runs the loop and asks for the push, a person reads the same dry run and confirms, and only then is anything written to Neo4j" src="architecture-docs/diagrams/who-can-push.svg" width="820">
</picture>

For the demo store alone:

```
relate serve --database demo/store.rl --mcp stdio --read-only
```

## Measured

- One million relationships pulled in 124 seconds.
- A clean start to a reviewed push in 160 seconds, with the image built.
- Both examples fit in one Aura Free instance.

These are one laptop's numbers on synthetic data.
[Every number, with the run that produced it](architecture-docs/98-measured.md).

## How it was built

One Claude session directed the build from a written plan, and Claude
builders took one written brief each. Nothing merged without its test. One person owns the project and reviews it.

## Where it goes next

An example per use case: financial crime, churn, supply chain and identity. Each is one folder under `lab/packs/`,
on the same core. [The build status](architecture-docs/99-build-status.md) has the list.

Eastridge Analytics builds machine learning and AI systems on knowledge graphs. We design the ontology, build the
graph and its pipelines, and ship the models and agents that run on it.

## Read more

[The walkthrough](demo/README.md) · [The architecture pages](architecture-docs/README.md) ·
[The website](https://subgraph-lab.eastridge-analytics.com)

Working on the code, or pointing an agent at it? Start with [`CLAUDE.md`](CLAUDE.md). A change that makes a page
wrong changes the page in the same commit.

MIT, see [`LICENSE`](LICENSE). Built for the Relate by Neo4j hackathon.
