Section 0 (tree node names) is commit `478d1fb` on `next-action`; load Aura from it.

# The integration: docs, decisions and the proof of the whole branch

7 December 2026, on `next-action` from `0d7fa89` (the join). One builder, the integrator. Every notes file under
`reviews/next-action-*.md` was the input: each one's proposed text is folded into the pages it names, checked against
the code, and changed where the code or a newer notes file disagreed (listed below). The join's notes win over older
ones.

## Section 0: every kept tree node has a name

Commit `478d1fb`, on its own. The core names each kept node (`lab/mapping/tree.py`, `node_names`, and
`MapTree.names()`); `map_tree.parquet` gains `name` (String, after `label`); the next-action pack writes it back as
`MapCluster.name` (in `CLUSTER_PROPS` and the spec's `required`), the tree route serves it (`NaTreeNode.name`; the
schemas regenerated with `python -m lab.packs.next_action schemas`), and the screen's `nodeName` shows it (the root stays
"All conversations"). The mock tree carries names in the same form.

The rule:

| Node | Name |
|---|---|
| The root | `All` |
| A headline cluster | `Cluster N`, N its headline label |
| A finer cluster under headline N | `Cluster N.k` |
| A finer cluster directly under the root | `Noise cluster k` |

k counts from 1 among siblings, the largest first, then by key. **The choice for a finer cluster under the root**: its
rows are all headline noise (a level-2 leaf with no headline ancestor is disjoint from every headline cluster), so
`Noise cluster k` says where it came from, uses the word pages 09 and 10 already use for label -1, and cannot be read
as a headline cluster's number. Tested on the nested data (the stray blob is `Noise cluster 1`) and on a hand-made list
(ties by key, several under the root), in the pack's staging, route and live tests, and on the screen.

## The decisions on 08

Numbered from 75 in the order they were made. Decisions on `main` (55 and below) are not edited: each that a new one
supersedes or narrows gets a one-line pointer.

| No. | Decision | From | Where I changed the proposed text, and why |
|---|---|---|---|
| 75 | The round trip's core is generic and public | carve | The test is `tests/core/test_import_direction.py` (it moved). "`group_key` ... which the pack's `cluster_key` calls" dropped: since the map track the tree's key is `node_key`, sha1(run, lowest member, size), not `group_key` |
| 76 | The fraud example is a pack, on by default | fraud move | Added the merge's gate: with `LAB_PACKS` unset and with `fraud,next_action` the fraud surface is `main`'s |
| 77 | The core names no use case | fraud move | Names the three core folders the scan covers (the merge's edit) |
| 78 | The demo bank's commands are `python -m lab.packs.fraud.generator` and `.load` | fraud move | As proposed, with the folder |
| 79 | The factor files live in `lab/packs/fraud/factors/` | fraud move | As proposed |
| 80 | One write-back engine in the core, driven by a spec | write-back | Added the last sentence: the next-action pack uses it, the fraud example keeps its own round trip (true in the code) |
| 81 | Maps and GNNs are capabilities of the lab | map | "an import of a pack or an example" (the boundary test now refuses `examples`); says in writing that it supersedes decision 14 |
| 82 | The cluster tree keeps three tiers from one fit | map | "for the next-action pack" on the setting, and "on the Windows host" on the seed-42 counts |
| 83 | The picture spreads; the clusters do not move | map | "on the Windows host"; the before figures cut to the one that matters |
| 84 | Decisions 52 and 59, narrowed: one database for both examples, opt-in | join | *Proposed, waiting for the owner*, as the brief says; names the compose override |
| 85 | Every kept tree node has a short name | section 0 | New |
| 86 | The core imports no model example; the Node2Vec loop lives in the core | this integration | New: the brief's move of `embed` and the import-direction rule |

The join's "empty `LAB_PACKS` means the default" and "decision 60, its names" are corrections in place (below), not new
numbers. The merge proposed no decision.

Corrected in place (57 to 74 were never published):

- **57.** Was "off by default ... `LAB_PACKS` ... empty by default ... gets none when it is empty ... six routes". Now:
  unset, empty or blank means `fraud`; `.env.example` ships `LAB_PACKS=fraud`; `fraud,next_action` adds the pack;
  `next_action` alone turns fraud off; eleven routes (six for the tools, five for the screen), six tools, the screen.
- **59.** The pack-written labels were `ConversationCluster` and `NextActionRun`; now `MapCluster`, `ReplayStep`,
  `NextActionRun`; a pointer to 84.
- **60.** The names: `map_*` and `next_action_*` (with `next_action_embedding` as the join kept it), `MapCluster`,
  `ReplayStep`, `NextActionRun`, `SPLITS_INTO`, `HAS_MEMBER`, `HAS_REPLAY_STEP`, `REPLAY_NEXT`, `REPLAY_CHOSE`, keyed
  `RECOMMENDED`, through the engine (80); `ConversationCluster`, `IN_CLUSTER`, `next_action_x`, `_y`, `_cluster*`
  retired; constraints on its own three labels only.
- **63.** Narrowed, marked *proposed, waiting for the owner*: the answer key stays out; a replay of test and holdout
  conversations may go back, for a run from simulated data, and cannot reach training.
- **71.** "11 clusters and no noise" says it is the Windows host's; the image's differs.
- **74.** The image's size and build time, measured here (below), replace "to measure".

Pointers added on `main`'s decisions: **13** (the seed loaders' rule, narrowed by 84), **14** (superseded by 81 and
86), **34** (narrowed by 86), **52** (the command since 78; narrowed by 84). The open table gains: 63's narrowing and
84 for the owner, `next_action_embedding` or `map_embedding` for the owner, and why the image and the host differ.

## Code I changed, each the smallest change

| Commit | Files | What |
|---|---|---|
| `478d1fb` | `lab/mapping/tree.py`, `lab/mapping/pipeline.py`, the pack's `writeback/tables.py`, `writeback/spec.py`, `contracts/graph.py`, `contracts/api.py`, `contracts/staged.py`, its schemas, `app/src/api/types.ts`, `app/src/components/NaTree.tsx`, `app/src/api/mockNextAction.ts`, their tests, pages 09 and 10 | Section 0 |
| `66d87f1` | `lab/mapping/embed.py`, `examples/node2vec/example.py`, `examples/node2vec/__init__.py` | The Node2Vec loop (`embed`, `EPOCHS`) moved verbatim into the core; the example imports it and keeps its `__main__`. The first pass still imports it through the example. Seed-42 on the host after the move: model `7b4d49db7fb105c5`, baseline `ac0fb78222a5f91b`, 45 tree nodes (1, 11, 33), no noise, learned test defeat 0.048, lookup 0.032: the join's numbers, so nothing moved |
| `66d87f1` | `tests/core/test_import_direction.py` | The core may not import `examples` (with tests of the rule); the docstring names the three core folders |
| `66d87f1` | `tests/core/test_writeback_spec.py`, `tests/core/test_mapping_pipeline.py` | Their out-of-bounds lists match the import-direction test (`lab.packs`, `examples`) plus each one's own layering (the engine never reaches `lab.api`; the map and GNN code never reach `lab.contracts`, `lab.api`, `lab.roundtrip`). `lab.adapters`, `lab.runs`, `lab.pipeline` (core since the fraud move) and the names of modules that no longer exist are gone |
| `66d87f1` | `app/src/screens/Models.tsx` and its test | `FACTOR_FILE` is `lab/packs/fraud/factors/factors.yaml` |
| `66d87f1` | `app/src/api/types.ts`, `components/code.ts`, `components/ScoreParts.tsx`, `state/run.tsx` | Comments only: the contracts' new paths (the fraud move notes' list) |
| `66d87f1` | `lab/packs/next_action/__main__.py`, `tests/next_action/test_loader.py` | The director's finding on Aura: `load` without `--alongside` beside the bank printed a traceback. It now prints `Refused: <reason>. This loader only fills an empty database or finishes its own load. Nothing was written.` on stderr and exits 2, as the bank's loader already did (checked: `lab/packs/fraud/generator/load.py` catches `Refused`, prints, returns 2). One new test |

The wheel's package list is unchanged (`lab`, `examples`): the moved code stays inside `lab`, and the image built and
ran it (below).

## The director's Aura numbers

The director measured A7, the fraud walk, both examples in one database and a next-action run on an Aura Free instance
on 7 December, without `--record`. `tests/acceptance/check_measured.py` needs a record for every row on 98 with a
number, so I wrote four records in `measured/` from the numbers the director sent (`20261207-aura-a7`,
`-aura-nextaction`, `-aura-walk`, `-aura-nextactionrun`), each saying it was transcribed, not written by
`tools/measure.py`, and leaving out the instance id. Two more records transcribe the join's next-action walks
(`20261207-walk-nextaction-host`, `-image`), so 98 can carry them. Pages 01, 07, 09, 98, 99 and the README say what
was measured; the next-action run's second push and retract on Aura are not measured yet (the run stays there for a
Bloom check). The director's two stale lines (README and 07, `python -m generator.load`) are fixed.

## Where the host and the image part

At most 45 minutes, no attempt to make them equal; about 20 minutes used. One probe script, run on the Windows host
and inside the lab image (`sgl-na-k-lab:judge`, Docker Desktop's WSL2 Linux) on the same seed-42 `default` frames,
saved each step's output; a second ran the model's start. The library versions are the same on both.

| Step | Result |
|---|---|
| The frames | The image's own `generate --size default --seed 42` writes the host's 12 Parquet files byte for byte |
| The graph read back from a Relate store, every label and type | Identical |
| The edges Node2Vec walks; torch's `rand` and `randperm` after `manual_seed(42)` | Identical |
| Node2Vec's vectors | **The first difference**: at most 2.3e-6 apart, every label |
| The pooled conversation vectors | At most 1.5e-7 apart |
| UMAP to 5-D, fed the host's exact pooled vectors inside the image | A different layout: up to 33.5 apart. UMAP is not reproducible across these platforms even on identical input |
| HDBSCAN, fed the host's exact 5-D points inside the image | The host's labels exactly |
| The map | Host 11 clusters, 0 noise, 1 / 11 / 33 nodes; image 11 clusters, 52 noise, 1 / 11 / 37 (the join's image numbers) |
| The training set (decision points, targets, weights, actions) | Identical |
| The GNN's initial weights after `manual_seed` | **The model's first difference**: 19 of 176 tensors differ, by at most 6e-8. torch's `normal_` on 64 values differs by the same; on 8 values, and `uniform_`, not at all |
| Two epochs of training | The loss agrees to the six places it is printed; the weights differ, and the final model is another |

So the map parts at Node2Vec's float rounding and UMAP turns that into another layout; the model parts at its seeded
initialisation. Why the rounding differs (vector instructions, the math library, thread order) is not measured. The
director's Aura run, pulled into the lab on the host, gave the host's map and model: the source of the graph does not
matter, the machine does. Written on pages 09 ("Reproducibility") and 10 ("Reproducibility").

## Verification

One Windows 11 machine, 7 December 2026. The code under test is `66d87f1`'s; every later commit changes only docs and
records (the default suite ran again on `af56c12`, and the two test files that read docs ran on the last commit).

| Check | Result line | Wall time |
|---|---|---|
| `uv run ruff check lab tests tools examples` | All checks passed! | 1 s |
| `uv run pytest -q` (at `66d87f1`, an early check) | 1066 passed, 1 skipped, 56 deselected, 5 warnings in 772.88s | 782 s |
| `uv run pytest -q` (at `af56c12`, alongside the image rebuild) | 1066 passed, 1 skipped, 56 deselected, 5 warnings in 715.90s | 733 s |
| The fraud live suite, own Neo4j on 27697 and 27484 (the merge notes' command) | 34 passed, 921 deselected in 356.71s | 366 s |
| The next-action live suite, own Neo4j on 28697 and 28484 | 14 passed, 151 deselected in 370.60s | 385 s |
| The write-back engine's live test, own Neo4j on 31697 and 31484 | 3 passed in 76.47s | 83 s |
| `npm run typecheck` | clean (no output) | 28 s |
| `npm test`, alone on the machine | Test Files 16 passed (16), Tests 320 passed (320), Duration 165.50s | 172 s |
| `uv run python tools/check_docs.py` | mermaid blocks: 11, problem files: 0; all 11 blocks render in Chromium (`--mermaid`) | 1 s |
| `tests/acceptance/check_measured.py` (A8) | A8 passes | 1 s |
| The doc-reading tests on the last commit (`test_acceptance.py`, `test_check_docs.py`) | 15 passed, 1 skipped, 4 deselected in 72.05s | 83 s |
| Seed-42 run on the host after the embed move (`run --frames`, generate first) | model `7b4d49db7fb105c5`, baseline `ac0fb78222a5f91b`, 11 clusters, 0 noise, 45 tree nodes; test defeat logged 0.296, lookup 0.032, learned 0.048 | about 5 min to the review step |
| The image: `docker compose build --no-cache --pull lab` in a clean clone, own tag `sgl-na-k-lab:judge` | built; 1.18 GB compressed, 5.34 GB unpacked; 596 s of it exporting | 860 s (876 s with the licence check) |
| `tools/check_licenses.py` inside the image | 99 distributions, 0 to look at: none | in the above |
| A1, `tests/acceptance/a1_walk.py --dir CLONE --record` | connect 11.1, models 0.8, slice 8.6, run 137.9, review and push 32.6: walk 191.1 s; `compose up` 786.3 s (it rebuilt the dependency layer) | 983 s |
| The judges' next-action path from the same clone | override `up --build` 908 s; seeds 8, 27, 18, 33 s; Start a run to done 259.2 s; push 11.5 s; the screens checked; `down -v` 16 s | 321 s for the screen part |

The first two `npm test` runs failed while the machine was loaded (the image export, the live suites, the stack
starting): 1 failure, then 6, each a `findByRole` that waited its default 1 s for the map or a run picker (two of the
six in screens this branch did not touch). Alone on the machine all 320 pass. That timing is worth a look by the
screen's owner; I changed nothing for it.

The image run's map and model equal the join's image numbers: 1 / 11 / 37 tree nodes, 52 noise, model
`bb2bcde18dd6debe`, learned test defeat 0.080 (logged 0.296, lookup 0.032, the no-graph baseline 0.080); 419 replay
steps for 140 conversations; 1,156 `RECOMMENDED`. The compose seed's frames are byte for byte the host's. Copied out
before `down -v`. Then the project's containers, volumes and network went with `down -v`, the image was removed (the
two builds before it were already untagged and gone), and the clone deleted. No container, volume or image with the
`sgl-na-k-` prefix is left. The A1 push wrote what the director's Aura walk wrote: 14,579 rows, 7,325 created,
7,254 updated.

The app against a real server with both examples on (the judges' stack above, headless Chromium at 1280 by 900):
Connect, Slice, Models, Run, Results, Review and push, Timeline and Next action each loaded with its heading, a
`scrollWidth` of 1280 and no element past the window. The Next action screen showed the run with 11 of 11 steps done,
the map of 700 dots, the cluster tree, a held-out conversation (what the agent did, the model's top three at each
turn, what the model would do), and the review and push; the tree, every row opened, read `All conversations`,
`Cluster 0` to `Cluster 10`, `Cluster N.k` under each, and `Noise cluster 1` to `3`, with no key anywhere.
The screenshots were looked at and not committed.

## Public paragraphs changed, for the owner's approval

All drafts in place. Against `main`:

**README.md**
1. The opening: "A general lab for graphs in Neo4j ..." and the paragraph naming the two worked examples.
2. The heading "Fraud today, other verticals next" is "Two examples today, other verticals next".
3. "Nothing in the loop is specific to fraud except `factors.yaml` and the generator ..." is "Nothing in the core is
   specific to fraud: everything that is lives in `lab/packs/fraud/` ...".
4. New: "Next action, beside the bank": the join's copy-paste paragraph, then "On this simulated data a lookup table
   does as well as the GNN ... not across platforms".
5. "How it uses Relate": "What the graph models" and "Where the data lives" each gain the next-action example.
6. The Relate table's "Where" column names the moved files (`lab/packs/fraud/...`, `lab/writeback/`).
7. "How the pieces fit": every row's code path follows the move, and rows for the core, the write-back engine, maps
   and GNNs, and the next-action example.
8. "In the product": "nine tools ... (and six `next_action_*` tools with the second example on)".
9. "What is measured, and what waits": the test counts, Aura Free measured, what still waits.
10. "Before you start": the disk row (5.34 GB) and the time row (860 s on 7 December beside 383 s).
11. The Aura command: `python -m lab.packs.fraud.generator.load`.

**demo/about/about.md** (and `about.html`, rebuilt with `demo/build_about.py`)
1. "The short version", third bullet: a sentence on the second use case.
2. "What you're looking at", first paragraph: "The second one, next action, is in the repo beside it."
3. "Where it goes next": the factor file and the demo data "sit in the fraud example's own folder".
4. "Today the lab ships the fraud pack." is three sentences on the two use cases, ending with the lookup table.
5. "Read from the repo": the nine-tools row's paths follow the move; a row for the second use case.

## The names check

`git diff main...next-action` (with this branch's commits), added lines only: no private product name, no client or
person name, no local machine path. "nba" appears ten times, every one inside `RunBase`. False positives kept: a
`C:/path/to/generator/folder` placeholder in a tool's docstring, a `C:\c\...` fragment in the wave-0 notes describing a
Git Bash path error, and the repo's public GitHub URL. The records this integration wrote carry no local path (the
two that `tools/measure.py` wrote had theirs replaced by a description of the command).

## What I could not do, or did not

- `demo/next-action/video.md` did not exist when I finished, so `architecture-docs/video.md` names it in code, not as a
  link (`tools/check_docs.py` fails on a link to a missing file). Make it a link once the file is there.
- The next-action run's second push and retract on Aura are the director's, not measured yet; Bloom is not opened.
- Why the rounding differs between the host and the image is not measured; nothing tries to make them equal.
- The image's `up --build` rebuilt the dependency layer twice after the no-cache build (Docker kept no cache), so
  both `compose up` times include a rebuild and an export; a judge's first `up --build` is the 860 s build.
- The timing of the app's screen tests under load (above) is reported, not changed.
- Owner's calls left open on 08: decision 63's narrowing and decision 84 (both proposed), and `next_action_embedding`
  or `map_embedding`.
