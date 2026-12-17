# lab

The Python package: everything from the pull to the push. The pages in
[`architecture-docs/`](../architecture-docs/README.md) say why. This says where.

The core names no use case and imports no model example; each worked example is a folder under `packs/`, and
`packs/__init__.py` is the one module that loads one (decisions 77 and 86). The fraud example is on by default and holds the lab's own runs; the next-action pack is on with
`LAB_PACKS=fraud,next_action`.

| Folder or file | What is in it | Page | Tests (in `tests/`) |
|---|---|---|---|
| `common/` | The helpers every module uses: settings, ids and `group_key`, the store, the Neo4j driver (the one place a driver is made, quiet about notifications), the `relate` CLI with `DO_NOT_TRACK=1` on every call, batching, logging, the one lock around numba's parallel code (`numba_lock.py`, decision 91), and the error bases in `errors.py` that the routes and tools map to a status | [07](../architecture-docs/07-what-runs-where.md) | `core/test_common.py`, `core/test_import_direction.py`, `core/test_neo4j_quiet.py` |
| `contracts/` | The core's Pydantic models with their JSON schemas beside them: the run manifest, the staged-table check, the core's routes, the shapes every pack shares, the tool inputs of a run | [08](../architecture-docs/08-decisions.md) | `core/test_contracts.py` |
| `roundtrip/` | The round trip's generic mechanics, with public names a pack builds on: `pull.py`, `loader.py`, `indexes.py`, `stage.py`, `delta.py`, `push.py`, `ledger.py`, `retract.py`, `queries.py`. No pack, no payments shape | [01](../architecture-docs/01-the-round-trip.md) | `fraud/test_pull.py`, `core/test_loader.py`, `fraud/test_indexes.py`, `fraud/test_stage.py`, `fraud/test_delta.py`, `fraud/test_push.py`, `core/test_import_direction.py` |
| `writeback/` | The write-back engine any example uses: a `WritebackSpec` (property targets, own nodes, relationships, a run marker) drives the stage, the review, the person-confirmed push with the marker last, the resume, the Bolt fallback and the retract by run id. No example's labels | [01](../architecture-docs/01-the-round-trip.md), [09](../architecture-docs/09-next-best-action.md) | `core/test_writeback_*.py` |
| `mapping/`, `gnn/` | The map (the lab's one Node2Vec loop and Node2Vec over any graph, UMAP, HDBSCAN, the cluster tree with its node names, the spread 2-D layout, `map_points`) and the GNN (frames to `HeteroData`, the heterogeneous encoder, saved weights). No pack, no model example, no example's words | [10](../architecture-docs/10-maps-and-gnns.md) | `core/test_mapping_*.py`, `core/test_gnn_*.py` |
| `enrichment/` | Schema-agnostic subgraph enrichment: read-only Neo4j constraint and weight-property discovery, Cypher and search slicing, seven Python graph algorithms (including edge-weighted PageRank and Louvain, plus PyG Node2Vec), dynamic `WritebackSpec`, and `/api/enrichment/*` routes | [11](../architecture-docs/11-general-enrichment.md) | `test_enrichment.py` |
| `adapters/` | The table adapter: any Cypher on a run store as a Polars frame through Arrow | [03](../architecture-docs/03-models-and-adapters.md) | `fraud/test_adapters.py` |
| `api/` | The FastAPI app with the core's routes (health, connect, runs, resume), the worker, the MCP server, the run shell the packs share (`ops.py`, the push's person's door), and `relate serve --read-only=live` on the run's store | [06](../architecture-docs/06-the-app-and-the-agent.md) | `fraud/test_api.py`, `fraud/test_mcp.py`, `core/test_relate_server.py` |
| `pipeline.py`, `runs.py` | The generic step loop, and a run's generic half: its folder under `data/runs/<run_id>`, its two stores, its manifest | [00](../architecture-docs/00-overview.md) | `fraud/test_pipeline.py` |
| `settings.py` | Every setting on 07, loaded once, under three headers: the core, the fraud example, the next-action example. Judgment numbers live here and in `packs/fraud/factors/`, nowhere else | [07](../architecture-docs/07-what-runs-where.md) | |
| `packs/__init__.py` | The registry: `LAB_PACKS` (default `fraud`), the default pack (the one that holds the lab's runs: `lab.Run`, the worker, `python -m lab run` and `push`), each pack's routes and MCP tools in order | [09](../architecture-docs/09-next-best-action.md) | `next_action/test_pack_switch.py` |
| `packs/fraud/` | The fraud example: `run.py` (the facade the model examples call), `pipeline.py` (its steps), `generator/` (the demo bank), `factors/` (the factor and policy files), `contracts/` (its models and schemas), `slice/`, `adapters/`, `scoring/`, `summaries/`, `roundtrip/` (its side of the round trip) and `api/` (its thirteen routes, its nine MCP tools, the reads, the push command) | [01](../architecture-docs/01-the-round-trip.md) to [06](../architecture-docs/06-the-app-and-the-agent.md) | `fraud/` |
| `packs/next_action/` | The next-best-action pack, its own table in `packs/next_action/__init__.py` | [09](../architecture-docs/09-next-best-action.md) | `next_action/` |

`python -m lab serve` runs the API, the built app, the MCP tools and `relate serve` for the current run.
`python -m lab run RECIPE` runs a recipe end to end and stops before the push.
`python -m lab push RUN_ID` prints a run's review from the running lab, and with `--confirm` pushes it: a person's
confirm, beside the app's (decision 54). In Docker, `docker compose exec lab python -m lab push RUN_ID --confirm`.
