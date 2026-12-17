# 11 · General enrichment

Fraud detection and next best action each bring their own schema and domain models. General enrichment runs the same
four-step round trip on any Neo4j graph without a Neo4j GDS plugin. Point the lab at Aura or a local instance, slice a
subgraph by Cypher or by search, run local Python graph algorithms on the Relate copy, review the dry run, and push the
computed properties back under a single retractable prefix. Nothing is deleted.

```mermaid
flowchart LR
  neo[("Master Neo4j graph")]
  est["Read-only estimate<br/>labels · keys · memory"]
  rel[("Run Relate store<br/>store + push_store")]
  gds["Python GDS algorithms<br/>NetworkX · PyG Node2Vec"]
  rev["Dry-run review<br/>relate push --dry-run"]
  neo -- "SHOW CONSTRAINTS · slice" --> est
  est -- "pull" --> rel
  rel --> gds --> rel
  gds -- "stage keyed targets" --> rev
  rev -- "person confirms" --> neo
```

## Schema discovery and slicing

`lab.enrichment.slice` runs every Neo4j statement inside `session.execute_read(...)`. Every read is read-only.

On load, `GET /api/enrichment/schema` discovers:

1. Node labels and relationship types (`CALL db.labels()`, `CALL db.relationshipTypes()`).
2. Single-property node uniqueness constraints (`SHOW CONSTRAINTS`), which become the merge keys for write-back. When a
   label has no constraint, the slicer falls back to common identifier properties (`<label>_id`, `id`, `key`, `code`,
   `name`, `email`, `serial`) during estimation and warns when a label has no unique key.
3. Numeric relationship property candidates (such as `amount`, `weight`, `count`, or `value`), ordered so standard edge
   weights appear first.
4. Vector and full-text indexes (`SHOW INDEXES`), plus starter presets adapted to the live labels and relationship types
   present on the connected database.

A slice comes from one of two modes:

| Mode | Input | How it extracts the subgraph |
|---|---|---|
| `cypher` | Any read-only Cypher statement (including `UNION` path queries) | Walks every node, relationship, list, and path in the returned records up to `slice_cap`, keeping relationships whose two endpoints are in the slice |
| `search` | Search text, optional seed label, `k` seeds, and `0` to `3` hops | Scores candidate seed nodes across their properties and one-hop neighbor text, keeps the top `k`, and expands `hops` hops around them |

`POST /api/enrichment/slice/estimate` previews the node count, relationship count, local Relate memory footprint,
writable keyed labels, numeric edge-weight properties present in the slice, and ten sample nodes before a run starts.

## The local Relate run store

Each run lives under `data/enrichment/runs/<run_id>/` (`lab.enrichment.run.EnrichmentRun`) with two Relate stores:
`store` for the pulled and enriched subgraph, and `push_store` for staged write-back tables.

During `pull`, `_pull_into_relate` loads every extracted node under its Neo4j primary label with its scalar and
float-list properties intact, and loads every relationship with a per-edge `_rid` constraint so parallel relationships
between the same pair of nodes (for example, multiple transfers between two accounts) keep their individual properties.
After the algorithms finish, `_write_enrichment_to_run_store` stamps the computed `<prefix>*` properties onto `store` as
well. `lab.api.relate_server` watches `runs/`, `enrichment/runs/`, and `next_action/runs/` and serves whichever pulled
store is newest on ports `7474`, `7687`, and `7475` with `--read-only=live`.

## The seven algorithms

`lab.enrichment.algorithms.run_algorithms` runs the selected algorithms locally in Python over the pulled Relate store:

| Algorithm id | Library | Properties written (`<prefix>*`) | Edge weights |
|---|---|---|---|
| `pagerank` | NetworkX (`nx.pagerank`) | `pagerank` | Uses `weight_property` when selected |
| `louvain` | NetworkX (`louvain_communities`) | `community` (largest is `0`) | Uses `weight_property` when selected |
| `betweenness` | NetworkX (`betweenness_centrality`, sampled above 400 nodes) | `betweenness` | Unweighted shortest paths |
| `wcc` | NetworkX (`connected_components`) | `component` (largest island is `0`) | Unweighted topology |
| `degree` | NetworkX (`degree`, `degree_centrality`) | `degree`, `degree_centrality` | Unweighted connection count |
| `triangles` | NetworkX (`triangles`, `clustering`) | `triangles`, `clustering` | Unweighted closed triads |
| `node2vec` | `lab.mapping.embed` (PyG Node2Vec, L2-normalized; deterministic FastRP spectral fallback) | `embedding` (float list of length `16` to `128`) | Unweighted structural walks |

### Optional edge weights on heterogeneous slices

Real subgraphs often mix weighted relationships (such as `TRANSFER` or `PAYS` carrying `amount`) with unweighted
structural links (such as `OWNS`, `USES`, or `LIVES_AT`). When `weight_property` is set on `EnrichRunRequest`:

- Every relationship carrying a finite positive numeric value for `weight_property` contributes that float weight.
- Parallel relationships between the same endpoints accumulate their weights on the directed graph (for PageRank) and
  undirected graph (for Louvain).
- Relationships without that property, or with non-positive values, default to `1.0` rather than `0.0`, so structural
  links keep connecting owners, devices, and accounts instead of severing the graph or failing power iteration.

When `weight_property` is omitted, both graphs stay unweighted.

## Dynamic write-back spec and human push

General enrichment reuses the core write-back engine in `lab/writeback/` ([01](01-the-round-trip.md)) without custom
push Cypher. `lab.enrichment.run.writeback_spec` builds a checked `WritebackSpec` per run:

- One `PropertyTarget(kind="enrich_<label>", label=label, key=key_prop, prefix=prefix)` for each keyed customer label in
  the slice. Unkeyed nodes still participate in graph topology during algorithm execution, and are omitted from staging.
- One `RunMarker(label="EnrichmentRun", key="run_id", ...)` recording the prefix, slice mode, algorithms, target labels,
  and optional `weight_property`.

The prefix must match `^[a-z][a-z0-9_]{0,20}_$` (default `gds_`). Every staged row carries `<prefix>run_id` and
`<prefix>at`, `wb_review.preview` checks every target key against the master Neo4j graph before enabling the push
button, and `POST /api/enrichment/runs/{run_id}/push` refuses anything other than boolean `confirm: true`. A person
confirms every push.

## Routes and screen

`app/src/screens/Enrichment.tsx` sits first in the header switcher (`General enrichment`, `Next action`,
`Fraud detection`) and follows the same four steps as the other tabs: `Slice`, `Run & models`, `Results`, and
`Review and push`.

| Route | Method | What it does |
|---|---|---|
| `/api/enrichment/schema` | `GET` | Read-only labels, relationship types, uniqueness keys, weight candidates, indexes, and presets |
| `/api/enrichment/slice/estimate` | `POST` | Read-only count, memory estimate, writable labels, weight candidates, and sample nodes |
| `/api/enrichment/runs` | `GET`, `POST` | List enrichment runs or start a new background run (`pull`, `enrich`, `stage`, `review`) |
| `/api/enrichment/runs/{id}` | `GET` | Live `EnrichManifest` with per-step counts, timings, and notes |
| `/api/enrichment/runs/{id}/results` | `GET` | Community breakdown, ranked node table with original properties, and 180-node subgraph preview |
| `/api/enrichment/runs/{id}/review` | `GET` | Dry-run plan, missing-key check, and copyable Neo4j verification queries |
| `/api/enrichment/runs/{id}/push` | `POST` | Apply staged `<prefix>*` properties and write `EnrichmentRun` last (`confirm=true` required) |
