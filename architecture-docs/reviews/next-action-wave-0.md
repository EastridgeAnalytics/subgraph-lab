# Next-best-action pack · wave 0

6 December 2026, on a branch, cut from `main` at 8b6408e. The director alone. Not merged.

**Verdict.** Done. The pack's contracts, its scaffold, a working stub of the data path and the Relate route are in.
Off by default: with `LAB_PACKS` unset the suite that passed before passes again, with the nine tools and no pack route.
The map (B) and the recommender (C) are signatures and briefs, nothing more. Page [09](../09-next-best-action.md) is the
design; decisions 57 to 64 are on [08](../08-decisions.md).

## What landed

| Part | Where |
|---|---|
| The switch | `LAB_PACKS` in `lab/settings.py`; `lab/packs/__init__.py` names the routes and tools a pack adds; two hooks in the core, `lab/api/app.py` (routes) and `lab/api/mcp_tools.py` (tools) |
| Contracts | `lab/packs/next_action/contracts/`: graph, frames, simulator models, staged shapes, routes and tools, the run manifest; 29 JSON schemas in `contracts/schemas/`, a test fails when they drift |
| The stub | `lab/packs/next_action/sim/`: world, causes and best paths, scenarios, the simulator with common random numbers, the logged agent with P1 to P5 and the decoy, the oracle, a random policy, the scorecard, the splits, the writer |
| The data path | `graphdata/store.py` (the run store from the frames), `graphdata/frames.py` (the graph read from Relate), `graphdata/hetero.py` (a minimal `HeteroData`) |
| The run | `lab/packs/next_action/run.py` under `LAB_DATA_DIR/next_action/runs/`; `pipeline.py` with the step order; the CLI in `__main__.py` |
| Scaffold | `graphdata/pull.py`, `sim/loader.py`, `mapping/`, `writeback/`, `model/`: signatures, docstrings quoting 09, `NotImplementedError` |
| Routes and tools | `lab/packs/next_action/api/`: six routes, six tools; unbuilt ones answer 501 |
| Dependencies | scikit-learn 1.9.1, umap-learn 0.6.0 (with numba 0.68.1, llvmlite 0.50.0, pynndescent 0.8.0, joblib 1.6.0). `uv.lock` gained those six and moved nothing; they were an optional extra then and are default dependencies since decision 74 |
| Tests | `tests/next_action/`: 24 unit tests and one live test |

## Relate 1.1.0 with the pack's labels

A throwaway Neo4j 2026.08.1 community on Bolt 47697 and HTTP 47484, empty before and after. Every call ran with
`DO_NOT_TRACK=1`, the binary from `tools/install_relate.py` (sha256 796b78c82d05). The toy graph: one `Customer`, one
`Product`, one `Asset`, two `Conversation`, three `Turn`, two `Action`, thirteen relationships, a uniqueness constraint
per label, loaded over Bolt.

**Pull.** Into an empty store:

```
relate pull --from creds.env --database store --query "MATCH (cu:Customer)-[r:STARTED]->(c:Conversation) RETURN cu, r, c;
MATCH (c:Conversation)-[r:ABOUT_ASSET]->(a:Asset) RETURN c, r, a; ... ; MATCH (t:Turn)-[r:TOOK]->(x:Action) RETURN t, r, x"
pulled 10 new / 0 reused nodes, 13 new / 0 reused rels (+ 6 constraints, 0 indexes; 0 schema skipped) to store
```

5.5 s wall, most of it the process starting. The same pull again into the filled store:

```
Error: destination database is not empty; pull writes into an empty database only
```

**Read back.** `relate.connect(store, read_only=True)` and `lab.common.arrow.query_frame`: every label, every
relationship, the six constraints, and a joined Conversation, Turn, Action frame with its types (strings, integers).

**Stage.** A push store with constraints on `Conversation`, `Turn`, `Action`, `ConversationCluster`, `NextActionRun`; two
conversations with `next_action_x`, `next_action_y`, `next_action_cluster`, `next_action_run_id`, `next_action_at`, `next_action_embedding`; one cluster with
`IN_CLUSTER` from both; one `RECOMMENDED` from a Turn to an Action; one `NextActionRun`.

**Dry run.** `relate push --to creds.env --database push --labels Conversation,ConversationCluster,Turn,Action --dry-run`
planned six entities and printed its statements. The two that matter:

```
Conversation: UNWIND $rows AS row MERGE (n:`Conversation` {`conversation_id`: row.key.`conversation_id`}) SET n += row.props
(Turn)-[:RECOMMENDED]->(Action): UNWIND $rows AS row MATCH (a:`Turn` {`turn_id`: row.start.`turn_id`}) MATCH (b:`Action` {`action_id`: row.end.`action_id`}) MERGE (a)-[r:`RECOMMENDED`]->(b) SET r += row.props
dry run: 6 entities, 8 rows planned; nothing was sent
```

`NextActionRun` is not in the labels, so it is not planned. With `--rel-key RECOMMENDED:next_action_run_id` the relationship's
statement becomes `MERGE (a)-[r:RECOMMENDED {next_action_run_id: row.key.next_action_run_id}]->(b)`, merge key `next_action_run_id`.

**Push.** The same command without `--dry-run`, with `--rel-key RECOMMENDED:next_action_run_id`:

```
Action 1 0 1 · Conversation 2 0 2 · ConversationCluster 1 1 0 · Turn 1 0 1
(Conversation)-[:IN_CLUSTER]->(ConversationCluster) 2 2 0 · (Turn)-[:RECOMMENDED]->(Action) 1 1 0
pushed 8 rows in 6 statements (4350 bytes) in 5206 ms
```

(total, created, updated per entity.) Pushed again from the same store: every row updated, none created, 1107 ms. Then
`--labels NextActionRun`: one node created, and a `(dangling) 3 skipped` line for the relationships whose other end was not in
the labels, as the lab's own `LabRun` push shows.

**On Neo4j.** The conversation kept `outcome`, `quality`, `split` and `started_at` beside its new `next_action_*` properties;
the Turn and the Action kept theirs. `next_action_embedding` landed as `LIST<FLOAT NOT NULL>`. The cluster, its two
`IN_CLUSTER`, the `RECOMMENDED` with `next_action_score` and `next_action_rank`, and `NextActionRun` were there; nothing else was created.

**A second run, relationships only.** A second push store with the same Turn and Action under another `next_action_run_id`,
and a Turn the master graph does not have, pushed with `--types RECOMMENDED --rel-key RECOMMENDED:next_action_run_id`:

```
Action 2 0 2 · Turn 2 1 1 · (Turn)-[:RECOMMENDED]->(Action) 2 2 0
```

Two `RECOMMENDED` now joined the same pair, one per run. The missing Turn was created, bare (`{turn_id: 'CV-9999-01'}`):
`--types` merges both end nodes. So the pack checks every customer key on the master graph before a push, as the lab
does for accounts (decision 35).

**A relationship key in the store.** `CREATE CONSTRAINT FOR ()-[r:RECOMMENDED]-() REQUIRE r.next_action_rec_key IS UNIQUE` in
the push store: the dry run shows merge key `next_action_rec_key` for `(Turn)-[:RECOMMENDED]->(Action)` with no flag. The pack
uses this (decision 61).

**Retract.** Over Bolt: delete `RECOMMENDED` where `next_action_run_id` is the run, `DETACH DELETE` the run's
`ConversationCluster` and `NextActionRun`, `REMOVE` the run's `next_action_*` from its conversations. Run for both runs, it left the
graph as loaded, except the bare Turn the second push created. Then every node and constraint was removed: 0 nodes,
0 constraints, 0 indexes.

`tests/next_action/test_relate_route_live.py` does all of this again, on its own toy graph of ten nodes and eleven
relationships, and passed against the same Neo4j: `LAB_TEST_NEO4J_BOLT_PORT=47697 LAB_TEST_NEO4J_HTTP_PORT=47484
NEO4J_PASSWORD=... uv run pytest -m live tests/next_action/test_relate_route_live.py`, 1 passed in 5.4 s.

One mistake on the way, for the record: a relationship-constraint check first read an empty store and planned nothing,
because a Git Bash path reached Windows Python as `C:\c\...`. Redone with a Windows path, it planned as above.

## The tests

| Run | Result |
|---|---|
| `uv sync`, then `uv run pytest -q` before any change | 784 passed, 2 skipped, 38 deselected in 599 s |
| The same after, default install (no extra) | 807 passed, 3 skipped, 39 deselected in 390 s: the 784 and 23 pack tests; the extra's smoke test skips; the live route test is deselected |
| `uv run pytest -q tests/next_action` | 24 passed in 51 s; the UMAP smoke test is most of it (numba compiling) |
| `tools/check_licenses.py` with the extra | 109 distributions, 0 to look at |

## What the director decided that the code changed

- The pack keeps its own run folder, lock and push, because the lab's worker, `apply_push` and run list load lab runs
  and push the payments shapes. Its tools are six, not three: a run, its status, the map, a recommendation, the review
  and the push request.
- `RECOMMENDED` needs a merge key to keep one per run (decision 61).
- The scorecard has two qualities: the one a help desk can see goes into the graph, the one with the answer key does
  not (decision 63).
