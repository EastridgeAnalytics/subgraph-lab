# The carve, step one: a generic round trip

6 December 2026, on the `next-action` branch. One behaviour-preserving refactor so that two builders can work at
once: one moves the rest of the fraud example into `lab/packs/fraud/`, the other builds new core capabilities from the
next-best-action pack. Every HTTP status, error message, route, MCP tool, CLI command, setting, Neo4j property, file
written and key is as it was. The unit, live and pack suites ran before and after with the same counts, plus the new
`tests/test_import_direction.py`.

## The decision, proposed for 08

For whoever numbers it on [08](../08-decisions.md); this file does not edit that page.

> The core's round-trip layer is generic and public. `lab/roundtrip/` holds the mechanics any pack needs, with public
> names: the fresh store and `relate pull`, the Bolt fallback's readers and its one writer, the loader, the checks on a
> staged table, the dry run, the ledger, the push and its Bolt writes, and the reads behind a delta. It names no pack's
> labels and imports no pack. The fraud example's shapes (its pull statements and search indexes, its three staged
> kinds, its review, delta, push with `LabRun` last, and its retract) live in `lab/packs/fraud/roundtrip/`, and its key
> rules in `lab/packs/fraud/keys.py`. Errors carry their meaning on a small set of bases in `lab/common/errors.py`
> (`NotConfirmed`, `RunNotReady`, `NothingStaged`, `InvalidStaged`, `UpstreamFailed`), and `as_api_error` maps the
> bases to statuses, so the API layer imports no pack. The ledger takes the run marker label as an argument, so one
> ledger serves `LabRun` and `NextActionRun`. `lab.common.ids.group_key` is the one formula for a group's key, which the
> fraud example's `community_key` and the pack's `cluster_key` both call. `tests/test_import_direction.py` holds the
> line: the clean core imports no pack and nothing fraud-bound, and the two packs never import each other.

## The core API

What the next two builders build on. Every public name in `lab/roundtrip/*`, `lab/common/errors.py` and
`lab/common/ids.py`. A function that takes `run` takes anything with `id`, `paths`, `manifest`, `store()`,
`push_store()`, `close()` and `save()`, which `lab.common.store.RunLike` spells out; the lab's `Run` and
`NextActionRun` both fit.

### `lab/common/errors.py`

| Name | Purpose |
|---|---|
| `NotConfirmed` | A push or a retract asked for without a person's confirm; nothing was touched. 400 |
| `RunNotReady` | The run is busy or not far enough along (no store, a step not run, a slice over its cap). 409 |
| `NothingStaged` | Nothing in the push store to review or push; a `RunNotReady`. 409 |
| `InvalidStaged` | A results table breaks its contract; `errors` lists every way, the message says `staged table rejected: ...`. 422 |
| `UpstreamFailed` | Relate or the master graph failed or could not be read. 502 |

When an exception is two of these, `as_api_error` takes the first in this order. The pack's `NothingStaged` is both an
`UpstreamFailed` (through `PushError`) and a `NothingStaged`, and answers 409, as before.

### `lab/common/ids.py`

| Name | Purpose |
|---|---|
| `run_id(now, suffix)` | `run-20261112T214500Z-1a2b3c`, sortable by time |
| `sha1_hex(text)` | Hex SHA-1 of the UTF-8 text, the hash behind every key |
| `group_key(run_id, member_keys)` | sha1(run_id, then the lowest member key): the key of a community or a cluster |
| `canonical_json(obj)` | Sorted, compact JSON, the form every hash reads |
| `evidence_hash(obj)` | SHA-256 of the canonical JSON |
| `content_hash(obj, length)` | A short SHA-256 for recipes, factor files and weights |
| `iso_utc(dt)` | UTC ISO-8601 with a Z, the only timestamp the push store carries |

### `lab/roundtrip/pull.py`

| Name | Purpose |
|---|---|
| `MAX_WORKERS` | Parallel Bolt readers, at most four |
| `SUMMARY` | The regex for `relate pull`'s summary line |
| `PullError` | A pull could not give the run a store to work on (a `RunNotReady`, 409) |
| `StoreNotEmpty` | The run store already holds nodes; start a new run |
| `PullCounts` | What a pull put in the store, with relate's unreliable reused counts kept for the log |
| `PullResult` | The route, counts, seconds, indexes and fallback reason of a pull |
| `parse_summary(text)` | `relate pull`'s summary line as `PullCounts` |
| `unreachable_reason(err)` | Why the Query API counts as unreachable, or None; the only reason to fall back to Bolt |
| `BoltPull` | The type of a pack's Bolt read: `(run, stmts, settings) -> PullCounts` |
| `fetch(run, stmts, settings, bolt_pull)` | `relate pull`, and the pack's Bolt read only when the Query API is unreachable; records the fallback |
| `relate_pull(run, stmts, settings)` | One `relate pull --query` into the run store; counts the store when the summary cannot be read |
| `require_empty(run)` | Refuse a run store that holds nodes or is not a Relate store |
| `reset_store(run)` | Remove what a failed pull left |
| `to_store_value(value)` | A Bolt value as a Relate parameter, its type kept |
| `Batch` | Nodes and relationships read from a stretch of records, keyed |
| `Writer(conn, keyed, flush_at)` | The one writer of a Bolt pull: new nodes, then relationships, through `load_rows` |
| `key_ranges(keys)` | Sorted keys split into up to `MAX_WORKERS` contiguous ranges |
| `run_jobs(driver, database, jobs, keyed, chunk, single_stream, writer)` | One reader thread per job feeding the writer; the first failure stops the rest and is raised |

### `lab/roundtrip/queries.py`

| Name | Purpose |
|---|---|
| `Scalar` | The JSON scalar types `--param` binds |
| `KEY_LO`, `KEY_HI` | The Bolt fallback's key-range parameter names |
| `SINCE`, `UNTIL` | The time-window parameter names |
| `ident(name)` | A label, type or property in backticks only when Cypher needs them |
| `literal(text)` | A Cypher string literal |
| `PullStatements` | Statements and their parameters; `query` is the text for `relate pull --query` |
| `param_args(params)` | `--param N=V` pairs, JSON values |
| `check_params(params)` | Refuse a parameter that is not a JSON scalar, with its name |
| `split_statements(text)` | Split on `;` outside strings, backticks and comments |
| `check_iso(name, value)` | The value when it is ISO-8601, else a ValueError naming `pull.<name>` |
| `CypherPull` | What `cypher_statements` reads from a pull spec: `mode`, `query`, `params` |
| `cypher_statements(spec)` | A recipe's own Cypher as `PullStatements` |

### `lab/roundtrip/indexes.py`

| Name | Purpose |
|---|---|
| `unique_constraint(label, key)` | `CREATE CONSTRAINT IF NOT EXISTS ... IS UNIQUE` |
| `constraint_count(conn)` | How many constraints a store has |
| `existing_indexes(conn)` | The names of a store's indexes |

### `lab/roundtrip/loader.py`

| Name | Purpose |
|---|---|
| `LoadError` | One row is bigger than Relate's 64 MB commit |
| `LoadStats` | Rows, batches, the largest batch, refusals, the batch size in force |
| `is_wal_refusal(exc)` | Relate's refusal of a commit that is too big |
| `load_rows(conn, statement, rows, start)` | Run an `UNWIND $rows` statement in batches that size themselves |

### `lab/roundtrip/stage.py`

| Name | Purpose |
|---|---|
| `FLOATS`, `INTS`, `TEXT` | The Polars types the checks accept as floats, integers and strings |
| `StagedError` | A table that breaks the staged-table contract (an `InvalidStaged`, 422) |
| `NodeShape(label, key)` | A label the push store holds and its merge key |
| `RelShape(type, start, end)` | A relationship type between two shapes; `entity` is relate's name for it |
| `bad_floats(series)` | Why a float column cannot be sent (NaN, infinity, a null in a list), else None |
| `temporal_error(name, what)` | The refusal for a date or datetime column (decision 23) |
| `fill(df, name, value, errors, must_equal)` | Add a column with a value, or fill its nulls; check it equals the run id when asked |
| `temporal_columns(df)` | Columns that hold dates or datetimes |
| `prepare_lab_node(run, df, key, allowed, required, special, kind)` | A table of one of the run's own node kinds, checked, with `run_id` and `created_at` filled |
| `load_frame(conn, statement, frame, make_rows, settings)` | A frame into a store through the loader, slice by slice |
| `next_parquet(run, kind)` | The path of the next Parquet copy of a staged table |
| `record_stage(run, counts)` | Add to the `stage` step's counts, and forget a half-finished push |

### `lab/roundtrip/delta.py`

| Name | Purpose |
|---|---|
| `NEW`, `BUCKETS` | The score-change buckets |
| `DeltaError` | The master graph could not be read over Bolt (an `UpstreamFailed`, 502) |
| `bucket(change)` | The bucket of a score's move |
| `sample_positions(n, sample)` | Up to `sample` row numbers spread evenly, the same every time |
| `master_session(session, settings)` | The caller's open Bolt session, or a new one for the block |
| `read_remote(session, query, **params)` | A read transaction on the master graph |
| `missing_on_master(session, label, key, keys, batch)` | The keys no node of that label has on the master graph |
| `missing_count(session, label, key, keys, batch)` | How many of them |

### `lab/roundtrip/ledger.py`

| Name | Purpose |
|---|---|
| `DANGLING` | Relate's entity name for skipped relationships |
| `Failure` | The line `relate push` wrote when it stopped |
| `clean(text, limit)` | A relate message with no credentials, bounded |
| `parse_failure(error_line)` | The failure line as a `Failure` |
| `rel_type_of(entity)` | The relationship type in relate's entity name, or None for a label |
| `parse_report(report, batch_size, returncode, failure)` | A `relate push --json` report as `PushEntity` rows, landed or not |
| `blockers(plan)` | Why a plan must not be pushed: rows relate would skip |
| `marker_entity(marker, landed, error)` | The ledger's line for the run marker |
| `fresh(plan, marker)` | A new push: every planned entity not landed, then the marker |
| `has_pending(entities)` | Whether anything has not landed |
| `reconcile(previous, plan, marker)` | A resume: keep what landed, take the plan for the rest, the marker last |
| `nothing_landed(entities, marker)` | No entity but the marker has landed |
| `pending_labels(entities, marker)` | Node labels not landed, without the marker |
| `pending_types(entities)` | Relationship types not landed |
| `merge(entities, reported, kinds)` | Fold a push report into the ledger, counting only `kinds` |
| `invalidate(manifest)` | Forget a half-finished push after a new stage |

### `lab/roundtrip/push.py`

| Name | Purpose |
|---|---|
| `PushError` | A review or push stopped (an `UpstreamFailed`, 502) |
| `PushNotConfirmed` | `apply` without `confirm=True` (a `NotConfirmed`, 400) |
| `constraints_missing(session, own)` | Which `(label, key)` uniqueness constraints the master graph lacks |
| `dry_run(run, settings, labels, with_text)` | `relate push --dry-run --json` over `labels`, parsed, and its text |
| `settled(manifest, before)` | The run's status once a review has finished |
| `waiting_since(manifest)` | When an agent asked for the push, unless a push landed since |
| `staged_pairs(conn, rel)` | The key pairs of every link of one type in the push store |
| `stopped_summary(entities)` | What landed and what did not, for a stopped push's message |
| `relate_call(run, settings, creds, flag, names, kinds)` | One real `relate push` of `--labels` or `--types`, folded into the ledger; `ok`, `failed` or `unreachable` |
| `utc_iso(text)` | An ISO time as the UTC Z form, or None |
| `bolt_nodes(session, conn, shape, batch)` | One label's nodes MERGEd on the master graph over Bolt |
| `bolt_rels(session, conn, rel, batch)` | One type's links MERGEd on the master graph over Bolt |

### `lab/roundtrip/retract.py`

| Name | Purpose |
|---|---|
| `RetractNotConfirmed` | A retract without `confirm=True` (a `PushNotConfirmed`, 400). Each pack's retract is in its pack |

## What moved where

| Was | Now |
|---|---|
| `lab/roundtrip/pull.py` `pull`, `_keyed_labels`, `_bolt_pull` | `lab/packs/fraud/roundtrip/pull.py` (`bolt_pull` is public: `tools/measure.py` calls it) |
| `lab/roundtrip/push.py` `OWN_CONSTRAINTS`, `preview`, `apply` and their helpers | `lab/packs/fraud/roundtrip/push.py` |
| `lab/roundtrip/stage.py` the shapes, `stage`, `stage_disposition`, `push_store_counts`, `has_staged` | `lab/packs/fraud/roundtrip/stage.py` |
| `lab/roundtrip/delta.py` `compute` | `lab/packs/fraud/roundtrip/delta.py` |
| `lab/roundtrip/queries.py` `schema_statements`, `selected_links`, `account_keys_statement`, `pull_statements` | `lab/packs/fraud/roundtrip/queries.py` |
| `lab/roundtrip/indexes.py` `INDEX_NAMES`, the community properties, `create_indexes`, `ensure_account_constraint` | `lab/packs/fraud/roundtrip/indexes.py` |
| `lab/roundtrip/retract.py` `retract`, `RetractResult` | `lab/packs/fraud/roundtrip/retract.py` |
| `lab/common/ids.py` `alert_key`, `community_key`; `lab/common/store.py` `summary_cache_path` | `lab/packs/fraud/keys.py` |
| the pack's own `_fresh`, `_reconcile`, `_nothing_landed`, `_pending_labels`, `_pending_types` | gone: the core ledger with `NextActionRun` |

Each fraud module logs under the same logger name as before (`lab.roundtrip.pull` and so on), so the log reads the same.

## Still to move

The core modules that import fraud code today, for the fraud move:

| Module | Imports |
|---|---|
| `lab/__init__.py` | `lab.runs` (6), so importing any `lab` module loads `lab.runs` |
| `lab/__main__.py` | `lab.contracts.recipe` (39), `lab.pipeline` (40) |
| `lab/api/app.py` | `lab.api.results` (26) |
| `lab/api/ops.py` | `lab.api.results` (22), `lab.contracts.recipe` (39), `lab.runs` (51), `lab.slice.estimate` (145), `lab.packs.fraud.roundtrip.stage` (230), `lab.pipeline` (255), `lab.slice.search` (266), `lab.summaries` (319) |
| `lab/api/view.py` | `lab.contracts.recipe` (23) |
| `lab/api/worker.py` | `lab.runs` (96), `lab.pipeline` (106) |
| `lab/contracts/__init__.py` | `lab.contracts.evidence`, `factors`, `graph`, `recipe`, `staged` (6 to 11) |
| `lab/contracts/api.py` | `lab.contracts.evidence`, `factors`, `graph`, `recipe` (8 to 12). The pack imports `PushRequest` and `PushResult` from here |
| `lab/contracts/tools.py` | `lab.contracts.evidence` (15), `lab.contracts.recipe` (17) |

`lab/runs.py`, `lab/pipeline.py`, `lab/scoring/`, `lab/slice/`, `lab/summaries/`, `lab/adapters/` and `lab/api/results.py`
are fraud code themselves. They move whole.
