# A generic write-back engine in the core

6 December 2026, on `track/na-writeback` from `next-action` at `cd83212`. One builder. New files only: `lab/writeback/`
and `tests/core/test_writeback_*.py` with their `tests/core/conftest.py`. Nothing else in the repo changed, so the branch
merges beside the fraud move and the map and GNN move. The next-best-action pack still writes back through its own
`writeback/`; a later builder switches it to this engine (the spec it should build is below).

## What it is

The pack's way out (stage into a push store, review as a Relate dry run, a person confirms, `relate push`, the run marker
last, resume, the Bolt fallback, retract by run id) built once in the core and driven by a spec the example supplies. The
spec has three primitives and a marker; everything the engine does is derived from them, so no example writes Cypher for
its write-back and the engine names no example's labels. It keeps every rule the pack's version keeps: `confirm is True`
checked first; with `LAB_PERSON_CONFIRMS` on an agent's request records `push_requested_at` and sends nothing; a push
needs a review newer than the last thing staged; skipped rows and missing customer keys stop a push before anything is
sent; constraints only on the example's own labels, `IF NOT EXISTS`; the marker last; resume from the ledger; Bolt only
when relate cannot reach the Query API; retract leaves the graph as it was.

## THE ENGINE API

`lab/writeback/`. The spec's types and the errors import from `lab.writeback`; the functions from their modules
(`from lab.writeback import push, retract, review, stage`), so a module and its main function never share a name on the
package (exporting `stage` the function from the package would shadow `stage` the module, and a `monkeypatch` path through
it would silently patch the function).

### `lab/writeback/spec.py`

| Name | One line |
|---|---|
| `WritebackSpec(name, marker, targets=(), nodes=(), relationships=(), confirm_hint="")` | Everything one example writes back; checked when made (`SpecError` names every problem) |
| `PropertyTarget(kind, label, key, prefix, allowed=None)` | `<prefix>*` properties on existing customer nodes; stamps `<prefix>run_id`, `<prefix>at`; any non-prefixed column is refused; `allowed` narrows the prefixed ones |
| `OwnNode(kind, label, key, allowed=(), required=())` | Nodes of a label the example owns; stamps `run_id`, `created_at`; staging the kind again replaces the run's nodes of that label |
| `End(label, key, column=None)` | One end of a relationship: the node's label and key, and the table's column (defaults to the key; two ends of one label need their own, e.g. `parent_key`) |
| `Relationship(kind, type, start, end, key=None, prefix=None, allowed=None)` | `(start)-[:type]->(end)`; `key` gives a push-store relationship constraint and `relate push` merges on it; `prefix` stamps `<prefix>run_id`, `<prefix>at`. Between two customer labels both are required |
| `RunMarker(label, key="run_id", properties={})` | One node per run, pushed last on its own; maps and non-float lists in `properties` are written as JSON; the engine adds `<key>`, `finished_at`, `route_push`, `counts` |
| `SpecError` | A spec that cannot be used (a `ValueError`) |
| `spec_errors(spec)` | Every problem with a spec; empty means usable |
| `RUN_ID`, `CREATED_AT`, `MARKER_STAMPS` | The names the engine fills |
| `WritebackSpec.kinds` | kind -> primitive, in the spec's order |
| `WritebackSpec.node_keys`, `customer_keys`, `own_keys` | label -> key: every label the push store can hold; the customer's (checked on the master graph before a push); the example's own |
| `WritebackSpec.push_labels` | The `--labels` of a full push before absent labels are dropped; never the marker |
| `WritebackSpec.master_constraints` | `(label, key)` the engine may create on the master graph: own labels and the marker, nothing else |
| `WritebackSpec.push_store_constraints()` | The push store's constraints: one per label, one per keyed relationship type, all `IF NOT EXISTS` |
| `WritebackSpec.node_shape(label)`, `rel_shape(rel)` | The round trip's `NodeShape` and `RelShape` for a label or relationship |

### `lab/writeback/common.py`

| Name | One line |
|---|---|
| `WritebackRun` | The `Protocol` the engine needs of a run: `id`, `paths` (`push_store`, `staged`), `manifest`, `push_store()`, `close()`, `save()`. A `relate: dict` on the manifest is filled when present (decision 64) |
| `WritebackError` | A review or push stopped (a `PushError`, so an `UpstreamFailed`, 502) |
| `NothingStaged` | Nothing of the spec's kinds in the push store (a core `NothingStaged`, 409) |
| `ReviewNeeded` | No review newer than the last thing staged (a `RunNotReady`, 409, decision 37) |
| `WritebackNotConfirmed` | `apply` or `request` without `confirm=True` (a `PushNotConfirmed`, 400) |
| `WritebackRetractNotConfirmed` | `retract` without `confirm=True` (also a `RetractNotConfirmed`, 400) |
| `require_fresh_review(run)` | Raise `ReviewNeeded` unless the `review` step finished after the `stage` step |

A bad table raises the round trip's `StagedError` (an `InvalidStaged`, 422). `as_api_error` maps all of these unchanged.

### `lab/writeback/stage.py`

| Name | One line |
|---|---|
| `stage(run, spec, kind, df) -> int` | Check the table against its primitive (every problem at once, nothing written) and write it into the push store, replacing what that kind staged before |
| `staged_counts(run, spec) -> dict[str, int]` | kind -> rows of it in the push store |
| `checked(run, spec, kind, df)` | The table as it would be staged (stamps and relationship key filled); reads and writes nothing |
| `relationship_key(run_id, start, end)` | `sha1(run_id \| start \| end)`, a keyed relationship's key (decision 61's formula) |
| `ensure_push_constraints(conn, spec)` | The spec's push-store constraints |

### `lab/writeback/review.py`

| Name | One line |
|---|---|
| `preview(run, spec) -> Review` | The dry run and the master graph's side of it; records the `review` step; writes nothing else |
| `Review` | `run_id`, `plan` (`PushEntity` rows, created and updated counted on the master graph), `plan_text`, `staged` (per kind), `missing_on_master` (per customer label), `conflicts` (own label or relationship -> keys another run holds), `constraints_to_create`, `push_requested_at` |
| `selector(run, spec)` | `--labels` for a full push: the spec's labels the push store holds, never the marker |
| `dry_run(run, spec, settings, with_text)` | `relate push --dry-run --json` over the selector, parsed |
| `counts_of(run, spec)` | The staged counts, or `NothingStaged` |
| `staged_keys`, `missing_customer_keys(run, spec, settings, session)` | Customer keys in the push store; those the master graph lacks |
| `master_state(run, spec, settings, session)` | What a push would create, per entity, and the keys another run holds |
| `master_constraints_missing(session, spec)` | Which own constraints the master graph lacks (reads `UNIQUENESS`, `NODE_PROPERTY_UNIQUENESS` and `NODE_KEY`) |
| `counted(plan, created, missing)`, `notes(...)` | The plan with the lab's counts; the notes under relate's text |

### `lab/writeback/push.py`

| Name | One line |
|---|---|
| `request(run, spec, confirm) -> PushResult` | An agent's door: with `LAB_PERSON_CONFIRMS` on, records `push_requested_at` and sends nothing; off, it is `apply` |
| `apply(run, spec, confirm) -> PushResult` | A person confirmed: dry run, stop checks, own constraints, `relate push --labels`, the marker last; resumes a stopped push; Bolt only when relate cannot reach the Query API |
| `ensure_master_constraints(spec, settings)` | The spec's own constraints on the master graph, `IF NOT EXISTS` |
| `marker_props(run, spec, counts, route)` | The marker's properties as written |
| `bolt_relationship(session, conn, rel, batch)` | One relationship kind MERGEd over Bolt, on its key when it has one, with its properties |

### `lab/writeback/retract.py`

| Name | One line |
|---|---|
| `retract(run, spec, confirm) -> RetractResult` | Over Bolt: the marker first, then customer-to-customer relationships by `<prefix>run_id`, own nodes `DETACH DELETE` by `run_id`, then every `<prefix>*` property from the nodes a target stamped with the run |
| `RetractResult` | `deleted` (per marker, relationship or own label), `cleaned` (per target, nodes), `properties` (per target, names removed) |
| `retract_statements(spec, batch)` | The deletes in order, as `(what, statement)` |

### The next-action spec, as the joiner should build it

```python
from lab.roundtrip.push import utc_iso
from lab.writeback import End, OwnNode, PropertyTarget, Relationship, RunMarker, WritebackSpec

CLUSTER_PROPS = ("member_label", "level", "headline", "label", "size", "map_x", "map_y",
                 "defeat_rate", "mean_quality", "top_issue", "top_detected", "summary")


def next_action_spec(run) -> WritebackSpec:
    """Built per run: the marker carries the run's own facts. Staged kinds, in order: conversation_map,
    conversation_next_action, cluster, cluster_split, cluster_member, replay_step, replay_start, replay_next,
    replay_chose, recommendation (own nodes before the links that need them)."""
    m = run.manifest
    started = min((s.started_at for s in m.steps if s.started_at), default=None) or m.created_at
    conversation = End("Conversation", "conversation_id")
    step = End("ReplayStep", "step_key")
    return WritebackSpec(
        name="next action",
        marker=RunMarker("NextActionRun", "run_id", {  # None values are left out; params goes as JSON
            "started_at": utc_iso(started), "seed_fingerprint": m.seed_fingerprint, "model_hash": m.model_hash,
            "route_pull": m.routes["pull"].value if "pull" in m.routes else None, "params": m.params,
        }),
        targets=(
            # map_points.parquet: member_key -> conversation_id; x, y, cluster, cluster_key, leaf_key, prob -> map_*
            PropertyTarget("conversation_map", "Conversation", "conversation_id", "map_",
                           allowed=("map_x", "map_y", "map_cluster", "map_cluster_key", "map_leaf_key",
                                    "map_cluster_prob")),
            PropertyTarget("conversation_next_action", "Conversation", "conversation_id", "next_action_",
                           allowed=("next_action_logged_path", "next_action_replay_path",
                                    "next_action_replay_outcome")),
        ),
        nodes=(
            # map_tree.parquet: one row per tree node; member_keys and parent_key go to the two links below
            OwnNode("cluster", "MapCluster", "cluster_key", allowed=CLUSTER_PROPS,
                    required=("member_label", "level", "headline", "size")),
            OwnNode("replay_step", "ReplayStep", "step_key", allowed=("index", "reaction"), required=("index",)),
        ),
        relationships=(
            Relationship("cluster_split", "SPLITS_INTO", End("MapCluster", "cluster_key", "parent_key"),
                         End("MapCluster", "cluster_key")),
            Relationship("cluster_member", "HAS_MEMBER", End("MapCluster", "cluster_key"), conversation),
            Relationship("replay_start", "HAS_REPLAY_STEP", conversation, step),
            Relationship("replay_next", "REPLAY_NEXT", End("ReplayStep", "step_key", "from_step"),
                         End("ReplayStep", "step_key", "to_step")),
            Relationship("replay_chose", "REPLAY_CHOSE", step, End("Action", "action_id")),
            Relationship("recommendation", "RECOMMENDED", End("Turn", "turn_id"), End("Action", "action_id"),
                         key="next_action_rec_key", prefix="next_action_"),
        ),
        confirm_hint="python -m lab.packs.next_action push {run_id} --confirm, or the pack's push route",
    )
```

From the frozen artifacts: `cluster_member` is `map_tree.parquet` exploded on `member_keys` (`cluster_key`,
`conversation_id`), so each member has the one `HAS_MEMBER` from its deepest node; `cluster_split` is its rows with a
`parent_key`; `cluster` is the rest with `member_label` set and `x`, `y` renamed `map_x`, `map_y`. A recommendation's
`next_action_rec_key` may be left out: the stage fills `relationship_key(run, turn, action)`, the same value as the pack's
`recommendation_key`. The pack's routes keep their own `NextActionReview` shape; `Review` has every field it has, plus
`conflicts` and `constraints_to_create`, and `staged` is keyed by kind.

The joiner then: calls `stage.stage(run, spec, kind, df)` where the pack calls its own `stage`, `review.preview`,
`push.request`, `push.apply` and `retract.retract` from its ops; keeps its `require_fresh_review` in ops or drops it (the
engine checks too); and removes `lab/packs/next_action/writeback/` and the `ConversationCluster` and `IN_CLUSTER` names
(retired by `common.md`).

## Judgment calls

1. **A table is its kind's whole set.** The brief says restaging an own node kind replaces; the engine applies the same
   rule to all three primitives, so one rule holds: a property target's `<prefix>*` come off nodes the new table leaves
   out (and stale columns off the rest), a relationship kind's links are the new table's, an empty table clears the kind.
   An own node kept by the new table is updated in place, not deleted and re-made, so restaging the clusters does not drop
   the `HAS_MEMBER` links staged after them. A customer node left with only its key and no link leaves the push store.
2. **A relationship between two customer labels needs a key and a prefix.** The brief makes the key optional. Without
   one, relate keeps one relationship per type per pair, a later run merges onto the earlier run's and overwrites its run
   property, and neither retract can then put the graph back (decision 61's reason). Relationships touching an own node
   stay unkeyed and go with the node.
3. **The engine computes a keyed relationship's key**, `sha1(run | start | end)`, and refuses a given one that differs,
   as the pack refuses a wrong `next_action_rec_key`. Its value is the pack's `recommendation_key`.
4. **A link to an own node not staged is refused.** Staging MERGEs a relationship's ends; an own end MERGEd bare would
   have no `run_id`, be pushed as the example's node, and never be found by a retract.
5. **Another run's keys stop a push** (the review's `conflicts`): an own node or a keyed customer-to-customer relationship
   whose key the master graph holds under a different run id. A push would take it over and neither run's retract could
   restore the graph. It also stops an example that declares a customer label as its own.
6. **`apply` checks the fresh review itself** (decision 37), not only the ops layer, so every door to the engine keeps it.
   `request` checks it as well before it records the ask.
7. **The marker is deleted first in a retract**, so a run half taken back never looks whole ("if it is there, the run
   landed whole"). The pack deleted it third.
8. **A list of strings goes as JSON**, the core's rule for staged values (maps and lists that are not float lists become
   JSON strings), so `next_action_replay_path` lands as `'["a","b"]'`. Whether relate carries a native `LIST<STRING>` is
   to measure; if it does and the joiner wants Cypher's `IN` on paths, that is a change to the rule for every example.
9. **Staging keeps the run's status** (a pipeline still running stays running, a finished run stays finished); the pack's
   stage left it running.
10. **One own-node kind per label, prefixes that do not overlap on one label, one key per label, the marker's label used
   nowhere else**: each makes the retract or the derived constraints ambiguous, so the spec refuses them when it is made.
11. **The master constraint check reads `NODE_PROPERTY_UNIQUENESS`.** Neo4j 2026.08.1 names a node uniqueness constraint
   that way in `SHOW CONSTRAINTS` (checked on the test Neo4j); the core's `lab.roundtrip.push.constraints_missing` reads
   only `UNIQUENESS` and `NODE_KEY`, so it reports every constraint missing on this version. Harmless there (the create is
   `IF NOT EXISTS`) but the fraud review's note always lists them. Not changed: outside this track.

## Proposed decision for 08

> **One write-back engine in the core, driven by a spec.** `lab/writeback/` stages, reviews, pushes and retracts for any
> example from a `WritebackSpec` it builds: property targets (`<prefix>*` on existing customer nodes, stamped
> `<prefix>run_id` and `<prefix>at`), own nodes (stamped `run_id` and `created_at`, deleted by run id), relationships
> between keyed nodes (a key and a prefix when both ends are the customer's), and a run marker pushed last. The push store's
> constraints, the `--labels`, the master graph's constraints (own labels and the marker only), the customer keys checked
> before a push, the plan's counts, the Bolt fallback and the retract are all derived from the spec. A staged table is
> its kind's whole set. A key another run holds on the master graph stops a push, as a missing customer key does. The
> engine keeps decisions 32, 35, 37, 50, 54, 60 and 61 for every example, and names no example's labels.

## Proposed doc changes (for the integrator)

- `lab/README.md`, a row after `roundtrip/`: "`writeback/` | The write-back engine any example uses: a `WritebackSpec`
  (property targets, own nodes, relationships, a run marker) drives the stage, the review, the person-confirmed push with
  the marker last, the resume, the Bolt fallback and the retract by run id. No example's labels | [01](...), [09](...) |
  `core/test_writeback_*.py`".
- `01-the-round-trip.md`, "Where it lives": add "`lab/writeback/`: the write-back engine an example drives with a spec;
  the round trip's generic mechanics underneath it."
- `tests/README.md`: a third live suite, `tests/core/test_writeback_engine_live.py`, on its own Neo4j
  (`LAB_TEST_WRITEBACK_NEO4J_BOLT_PORT` and `LAB_TEST_WRITEBACK_NEO4J_HTTP_PORT`, defaults 31697 and 31484); the sentence
  "The two live suites never share a database" becomes three.
- `09-next-best-action.md`, "What goes back", when the joiner switches the pack: the table becomes the spec above
  (`map_*` and `next_action_*` on `Conversation`, `MapCluster` with `SPLITS_INTO` and `HAS_MEMBER`, `ReplayStep` with its
  three links, keyed `RECOMMENDED`, `NextActionRun`), and "Staging the same table twice changes nothing" stays true.
- `99-build-status.md`: the engine built, with its unit and live tests; the pack not yet switched.

## The tests

`tests/core/`: 72 unit tests without a Neo4j and 3 live ones. The unit tests run the engine on real Relate push stores
with stand-ins for `relate push` and the Bolt session in `tests/core/conftest.py` (`FakeRelate`, `FakeSession`, both
generic: they read the push store and name entities as relate does). They cover the spec's derivations and the specs it
refuses; the engine's boundary (no pack, nothing fraud-bound, no example label as a literal in its code); the confirm
gate with `False`, `None`, `"true"`, `1` and `"yes"`; an agent's request; the fresh review; every staging check (key,
prefix, allowed columns, NaN and infinity, dates and datetimes, JSON for maps, float lists kept, the run id); stamps kept
for an unchanged row and renewed for a changed one; a kind staged again replacing its rows; the selector; the derived
constraints, made on own labels only; skipped rows, a missing customer key and another run's key each stopping a push
with nothing sent; a resume of a push stopped mid-way; the marker last and its `finished_at` kept on a second push; the
Bolt fallback only on an unreachable Query API; the retract's statements, their order and the properties removed; and a
second spec on `Item`.

The live module, `tests/core/test_writeback_engine_live.py`, on its own Neo4j (`sgl-na-w-live`, Bolt 31697, HTTP 31484;
`LAB_TEST_WRITEBACK_NEO4J_BOLT_PORT` and `_HTTP_PORT`; a host that is not local is refused), hand-made tables of every
shape in `common.md` and the `Item` spec. It proves: the dry run lists all 11 entities, nothing skipped, no `(dangling)`;
the push refused without the JSON `true` and only asked for by an agent, the graph unchanged after both; the push lands
(6 conversations with `map_*`, 2 with `next_action_*`, a 4-node tree of depth 2 with 3 `SPLITS_INTO`, one `HAS_MEMBER`
per conversation, a 3-step replay whose `REPLAY_CHOSE` path reads back in order, 3 keyed `RECOMMENDED`, the marker; no
customer node made; 3 constraints added, all on own labels); a second push creates nothing and the snapshot is equal;
the `Item` run beside it; retracting both leaves nodes, properties and relationships equal to the snapshot before the
push, with only the four own-label constraints added; a `Turn` key the master graph lacks stops the push with nothing
sent, not even a constraint; with `NEO4J_QUERY_URI` at a port nothing listens on, the push falls back to Bolt and lands
the same snapshot as relate did (the marker's `route_push` and `finished_at` aside).

## Verification

| Check | Result |
|---|---|
| `uv run ruff check lab tests tools generator examples` | All checks passed |
| `uv run pytest -q` before (at `cd83212`) | 901 passed, 2 skipped, 51 deselected, 5 warnings in 1606.17 s (wall 1654 s; the machine was running two other builders' suites) |
| `uv run pytest -q` after | 973 passed, 2 skipped, 54 deselected, 5 warnings in 972.27 s (wall 988 s): the 901 and the 72 new unit tests; the 3 new live tests are the extra deselected |
| `NEO4J_PASSWORD=... uv run pytest -q -s -m live tests/core` | 3 passed, 72 deselected in 92.66 s (wall 105 s), on the final code. The round-trip test printed review 3.8 s, push 8.7 s, push again 5.3 s, retract 0.9 s, on a customer graph of 17 nodes and 3 relationships; one run on a shared machine, not numbers for [98](../98-measured.md) |
| `uv run python tools/check_docs.py` | problem files: 0 (this file is outside its scan; its `check` run on it alone flags nothing) |

## What I could not do, and what is left

- The pack is not switched to the engine: a later builder's job, by the brief. Until then two write-backs exist.
- Nothing was run against Aura, and nothing at the default simulator size: the live graph is hand-made and tiny. The
  engine's reads per push (one `IN $keys` read per own label and keyed type, one per batch of unkeyed pairs) are to
  measure at the default size.
- Whether `relate push` 1.1.0 carries a native list of strings is to measure (judgment call 8).
- `tests/test_import_direction.py` does not scan `lab/writeback/`: its `CLEAN_CORE` is outside this track. The engine
  holds its own line in `test_writeback_spec.py`; the integrator can add `"lab/writeback/"` to `CLEAN_CORE`.
- `lab/README.md` and `tests/README.md` are not edited, so the branch merges clean; their text is above.
- A property a restaged target drops stays on the master graph after an earlier push of the same run landed it (push
  never removes); the run's retract still takes it off with the rest of the prefix.
