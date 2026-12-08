# The join: next action on the core (engine, tree, replay, screen data, a judge's path)

6 December 2026, on `next-action` from `543b879` (the merge). One builder. This file holds what the integrator owns: the
decisions proposed for [08](../08-decisions.md) and the edits for pages [07](../07-what-runs-where.md),
[99](../99-build-status.md) and the [root README](../../README.md), which this branch does not touch.

## Decisions proposed for 08

For whoever numbers them; this branch does not edit 08.

> **An empty `LAB_PACKS` means the default.** `LAB_PACKS` unset, empty or blank (no pack named) turns on the fraud
> example alone, as before the fraud move; `.env.example` ships `LAB_PACKS=fraud`. `fraud,next_action` adds the
> next-action example; `next_action` alone turns the fraud example off. (Decision 57's "empty means none" no longer
> holds.)

> **Decision 63, narrowed: the answer key stays out of the graph; a replay may go in.** The answer key's own fields (the
> true cause, the planted pattern, the best path, the patience, the oracle quality) never enter the graph. A replay is
> the simulator's output, not the answer key: the learned policy's replayed steps on test and holdout conversations,
> written back (as `ReplayStep` chains and the replay path and outcome on the conversation) only for a run from
> simulated data. It cannot reach training: the pull names only the customer's labels and types, so neither
> `ReplayStep`, `MapCluster` nor any property the pack writes back comes into a run store's frames or a training graph
> (`tests/next_action/test_pull.py` and the live loop).

> **Decisions 52 and 59, narrowed: one database for both examples, opt-in.** Each seed loader fills an empty database
> or finishes its own load, and refuses anything else, by default. An explicit option on each
> (`python -m lab.packs.fraud.generator.load --alongside next_action` or `LAB_SEED_ALONGSIDE=next_action`;
> `python -m lab.packs.next_action load --alongside fraud` or `LAB_NEXT_ACTION_SEED_ALONGSIDE=fraud`) also accepts
> the other example's exact labels and relationship types, its write-backs included; the next-action example's data
> is accepted only with its `NextActionSeed` marker. Neo4j Community and Aura Free hold one database, so this is how the
> judges' compose profile and the video put both examples in one. The lab still writes to the master graph only
> through a confirmed push. *The wording waits on the owner; the owner's stand-in decided the option.*

> **Decision 60, its names: what the next-action pack writes back.** Through the lab's write-back engine, from one spec
> (`lab/packs/next_action/writeback/spec.py`): `map_*` (`map_x`, `map_y`, `map_cluster`, `map_cluster_key`,
> `map_leaf_key`, `map_cluster_prob`, stamped `map_run_id`, `map_at`) and `next_action_*` (`next_action_logged_path`,
> and where a replay exists `next_action_replay_path` and `next_action_replay_outcome`, stamped `next_action_run_id`,
> `next_action_at`) on existing `Conversation` nodes; its own `MapCluster` (one per kept tree node), `ReplayStep` and
> `NextActionRun` nodes; `SPLITS_INTO` (parent to child), `HAS_MEMBER` (one per conversation, from the deepest kept
> node that holds it), `HAS_REPLAY_STEP` (to every step), `REPLAY_NEXT`, `REPLAY_CHOSE` and the keyed `RECOMMENDED`.
> `ConversationCluster`, `IN_CLUSTER` and `next_action_x`, `_y`, `_cluster*` are retired. Uniqueness constraints on
> the master graph on its own three labels only.

## For the integrator: 07, 99, 08's wording, the root README, CLAUDE.md

- **07, the settings table.** `LAB_PACKS`: default `fraud`; "empty or blank means `fraud` too; `fraud,next_action` adds
  the next-action example; `next_action` alone turns the fraud example off" (the row says "Empty" today). New rows:

  | Setting | Default | What it is |
  |---|---|---|
  | `LAB_SEED_ALONGSIDE` | empty | `next_action`: the bank's seed loader also accepts the next-action example's seed and write-backs in the same database (its `NextActionSeed` marker required). Empty: strict, decision 52 |
  | `LAB_NEXT_ACTION_SEED_ALONGSIDE` | empty | `fraud`: the next-action seed loader also accepts the bank and its write-backs in the same database. Empty: strict, decision 59 |
  | `LAB_NEXT_ACTION_ANSWERS` | unset | The generator folder whose answer key evaluates a run from Neo4j that names none (the default `--answers`), so a run started from the screen or a tool has a replay. The compose override sets `/import` |
  | `LAB_IMAGE` (compose only) | `subgraph-lab:dev` | The lab image's tag, so a second clone on one machine builds its own |

- **07, the compose table.** A row for `compose.next-action.yaml`: "`docker compose -f compose.yaml -f
  compose.next-action.yaml --profile local up --build`: the lab with `LAB_PACKS=fraud,next_action` and
  `LAB_NEXT_ACTION_ANSWERS=/import`, and `next-action-seed` (profile `local`, after `seed-schema`): `python -m
  lab.packs.next_action generate --size ${LAB_NEXT_ACTION_SEED_SIZE:-default} --seed ${LAB_NEXT_ACTION_SEED:-42}
  --out /import`, then `load --frames /import` with `LAB_NEXT_ACTION_SEED_ALONGSIDE=fraud`, into the bundled Neo4j
  beside the bank; the frames on a volume the lab reads read-only."
- **99.** The next-action pack: on the write-back engine (the map tree, the replay chain and the recommendations written
  back), the screen's routes served, one database for both examples (opt-in), a judge's compose path; the decisions
  above. The fraud move's, the write-back's and the map's rows as their notes say.
- **08's wording.** Decision 57 ("empty means none"), 60 (the names above), 63 (narrowed), 52 and 59 (narrowed), as
  proposed above. Decision 60's text on page 08 still names `ConversationCluster` and `IN_CLUSTER` (lines 188 and 193
  today).
- **Root README.** The judges' path to the second example, after the fraud walkthrough's:

  > **Next action, beside the bank.** `cp .env.example .env`, then
  > `docker compose -f compose.yaml -f compose.next-action.yaml --profile local up --build`, the same text in Git
  > Bash and PowerShell. Open <http://localhost:8000/next-action> and press **Start a run**: the lab pulls the
  > simulated help-desk conversations from the bundled Neo4j with `relate pull`, maps them, learns a next action,
  > replays the held-out conversations, and shows the review. **Push to the master graph** writes the map tree, the
  > replays and the recommendations back after you confirm. The fraud walkthrough is unchanged.

- **CLAUDE.md** says `python -m lab.packs.fraud.generator.load` "refuses one that holds anything else (decision 52)".
  True by default; with `--alongside next_action` it also accepts the next-action example's seed. Whether CLAUDE.md
  should say so waits on the decision above. Not edited here.
- **Page 06**, "the next-best-action pack adds six tools": still true (the screen's five routes have no tool).

## What changed, in the order of the brief

| Commit | What |
|---|---|
| `307e2a5` | An empty or blank `LAB_PACKS` means `fraud`; `.env.example` ships `LAB_PACKS=fraud`; the pack's stale docstrings |
| `a10acf7` | Evaluation keeps the learned policy's replayed path in `artifacts/replay.parquet` (the frozen columns) |
| `5cdc772` | The pack writes back through `lab/writeback`: the spec, the tables from the frozen artifacts, thin doors; the retired names gone; the loader's guard lists; the decision-63 test |
| `85cc81e` | The screen's five routes, their models and schemas |
| `197f689` | Every Bolt driver the lab makes is quiet about notifications (a core change) |
| `ad0c6bc` | One database for both examples, opt-in: `--alongside` on both seed loaders |
| `2952c27` | A judge's path: `compose.next-action.yaml`, `LAB_NEXT_ACTION_ANSWERS`, `LAB_IMAGE` |
| `318a7b6`, `a765c56` | Page 09: the walk at the default size, the judge's path and its proof; these notes |

Outside the files the brief gave me, each the smallest change: `lab/common/neo4j.py` and `lab/api/connection.py` (the
quiet driver, tested in `tests/core/test_neo4j_quiet.py`); `lab/packs/fraud/generator/load.py` (its driver through
`neo4j_driver`, besides the coexistence option the brief gave me); `lab/settings.py` beyond the next-action fields
(`LAB_PACKS` as the brief said, and `LAB_SEED_ALONGSIDE` under the fraud header for the bank's loader); page 10 (one row
that the switch made wrong).

## Judgment calls

1. **Kind names.** The writeback notes' worked spec linked only the first replay step (`replay_start`); the kind is
   `replay_has_step` and links every step, as the brief says. The spec's kinds, in staging order: `conversation_map`,
   `conversation_next_action`, `cluster`, `replay_step`, `cluster_split`, `cluster_member`, `replay_has_step`,
   `replay_next`, `replay_chose`, `recommendation`.
2. **Who stages what.** The map step stages the four map kinds and `conversation_next_action` (the logged paths); the
   recommend step stages the recommendations, the replay chain and `conversation_next_action` again with the replay's
   path and outcome (a table is its kind's whole set, so the second staging replaces the first). Evaluate stays the
   simulator only. A run that maps but does not learn still has its logged paths; one that learns but does not map has
   no `map_*`.
3. **`next_action_embedding`.** The run spec's `vectors` (push each conversation's map vector) is kept, as
   `next_action_embedding` in the `conversation_next_action` target, so the spec behaves as before; the map step keeps
   the vectors in `artifacts/conversation_vectors.parquet` only when the spec asks, so the second staging can carry them.
   Whether it should be `map_embedding` is the owner's call (the frozen names do not list it).
4. **The review's `staged`.** `NextActionReview` keeps its shape and fields; `staged` is now keyed by kind (the engine's
   counts), where it was `conversations`, `clusters`, `members`, `recommendations`. The other fields and the routes,
   tools, statuses and messages ("map the run first", "Nothing was sent", 409, 400, 502) are as before. The engine's
   `conflicts` and `constraints_to_create` are not added to the pack's shape; they are in `plan_text`.
5. **`artifacts/recommendations.parquet`.** The recommend step keeps the staged top K in the run's artifacts, so the
   conversation route reads them without opening the push store (which a push or a review may hold).
6. **The screen's run list** counts `steps_done` and `steps_total` over the steps the run's spec asks for (seven for a
   full run, as the mock), never the push.
7. **`LAB_NEXT_ACTION_ANSWERS`** (unset by default) is new: without it a run started from the screen, which posts
   `{source: "neo4j"}`, has no answer key, so no evaluation and no replay. It is the default `--answers`; a spec's own
   folder wins. Today's behaviour is kept when it is unset.
8. **The judge's path is an override file.** A profile cannot set the lab's `LAB_PACKS`; `.env` lines would need an
   edit; a second lab service would be a second lab on the same data. `next-action-seed` sits under the `local` profile
   because it needs the bundled Neo4j, as the bank's seed does. The lab does not wait for it (it does not wait for the
   bank either); page 09 says to wait for `next-action-seed-1 exited with code 0`. A run started before then pulls a
   partial graph and its evaluation stops with "not the data run ... was built from".
9. **`LAB_IMAGE`** in `compose.yaml` (default `subgraph-lab:dev`): the proof had to build its own tag, and the brief
   forbids building `subgraph-lab:dev`. `.env.example` mentions it beside `COMPOSE_PROJECT_NAME`.
10. **The quiet drivers** use `notifications_min_severity="OFF"`, which needs a server with notification filtering
    (Neo4j 5.7 or later); the Query API the lab needs is 5.19 or later, so no supported server lacks it.
11. **The bank's loader with `--alongside next_action`** still refuses the bank's own write-backs (`Alert`,
    `RiskCommunity`, `LabRun`), as it always has; the next-action loader with `--alongside fraud` accepts them (the
    brief: the other example's labels, its write-backs included).
12. **The screen's map draws y upward already** (`NaMap.tsx`: `MAP_H - ...`), as Bloom does, so nothing in `app/src/`
    changed. No screen type was wrong; nothing in `app/src/` changed at all.

## Found, not changed

- **Finer clusters are named by their 40-character key on the screen** (`NaTree.tsx`'s `nodeName`: "Finer cluster
  741ef799…"). Nothing overflows at 1280 wide, but the rows' columns no longer line up. The mock's keys were short. The
  type is right; the screen's owner may want "Finer cluster 1.2" or a short key.
- **The screen's step list shows every manifest step** (embed, dataset, stage, push too: "10 of 11 steps done"), where
  the run list counts seven of seven. Both are true; the owner may want one count.
- **After a retract, the push step's counts stay** from the last push while its status is pending (the engine resets
  the ledger and the status, not the counts).
- **Docker Desktop on Windows took about 15 minutes to export and unpack the image**, both times; and inside it the same
  seeds give another map (52 noise conversations, 49 tree nodes) and model (`bb2bcde18dd6debe`, learned test defeat
  0.080) than on the Windows host (none, 45, `7b4d49db7fb105c5`, 0.048). Page 09's numbers are the host's; the judges
  will see the image's. To measure: whether UMAP, HDBSCAN or torch differ by platform.
- **The shared Playwright browser** was on another builder's mock page (`localhost:5199`) when I opened the screen; I
  navigated it to my lab and left it on the judge's run.

## Verification

On this branch, one machine, one run each. The full default suite and the judge's image build ran at the same time, so
those two wall times are a busy machine's. Each live suite ran on a fresh container of its own, removed after.

| Check | Result line | Wall time |
|---|---|---|
| `uv run ruff check lab tests tools examples` | All checks passed! | 1 s |
| `uv run pytest -q` | 1063 passed, 1 skipped, 56 deselected, 5 warnings in 1249.70s | 1,277 s |
| The fraud live suite, own Neo4j on 27697 and 27484 (the merge notes' command) | 34 passed, 919 deselected in 442.93s | 456 s |
| The next-action live suite, own Neo4j on 28697 and 28484: `pytest -q -m live tests/next_action` | 14 passed, 150 deselected in 501.05s | 511 s |
| The write-back engine's live test, own Neo4j on 31697 and 31484 | 3 passed in 175.09s | 184 s |
| `npm run typecheck` | clean (no output) | 51 s |
| `npm test` | Test Files 16 passed (16), Tests 319 passed (319), Duration 241.82s | 254 s |
| `uv run python tools/check_docs.py` | mermaid blocks: 10, problem files: 0 | 2 s |
| The fraud move's surface script, after the `LAB_PACKS` fix: unset, `""`, `"   "` | identical to each other: 26 routes, 19 OpenAPI paths, 9 tools (the merge notes measured 13, 7 and 0 for `""`) | 8 to 9 s each |
| The same at the end of the branch | unset and `""` identical to the capture after the fix; `fraud,next_action` 37 routes, 29 paths, 15 tools: the fix's capture plus the screen's five GET routes, the MCP `tools/list` and instructions byte for byte the same; `next_action` alone 24 routes, 6 tools | 11 to 23 s each |

The skipped test is one fewer than the merge's (2) because `app/dist` was built for the screen check. The default count
grew by 30: the `LAB_PACKS` tests, the replay file, the staging and door tests as rewritten, the decision-63 pull test,
the screen's routes, the coexistence guards, the compose files, the answers setting and the quiet drivers; deselected
grew by 2, the live quiet-driver and two-seeds tests.

Live, on Neo4j 2026.08.1: the whole loop at `small` (`test_writeback_live.py`, the seed loader, `run_all` with the
Relate pull, the review, the agent's request that sends nothing, a person's push, the Cypher proof, a new run's pull
bringing none of it back, a second push creating nothing, the retract leaving every node and relationship as loaded);
both seeds in one database with and without `--alongside`; the quiet driver against a plain one. The walk at the default
size and the judge's path from a clean clone are on page 09.

## What I could not do

- Nothing on Aura (the director does that). Bloom not opened.
- The judge's path ran once, with one extra `-f` for this machine's exhausted Docker address pools. The image's size is
  not measured, and the platform difference in the map and the model is not explained.
- The screen was checked at 1280 wide on two runs (the walk's and the judge's); not at other widths beyond noting that at
  782 wide only the closed "View as table" table is wider than the window, with no page scroll.
