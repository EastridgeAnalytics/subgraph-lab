# The merge: the four track branches on `next-action`

6 December 2026, on `next-action` from `cd83212` (the core carve). One builder. A merge, not a rewrite: each track's
branch went in with `git merge --no-ff`, in the brief's order, and the only edits are the one conflict, the three new core
folders named in the import-direction test, and the README rows two tracks wrote for whoever merged them. Nothing on
pages 07, 08, 99 or the root README; the tracks' proposed decisions stay in their own notes files, unnumbered.

## The merges

| Commit | Branch | What came in | Conflicts |
|---|---|---|---|
| `2e44dff` | `track/na-fraud` (`f6b9fa4`) | The fraud example as a pack in `lab/packs/fraud/`, the tests in `tests/core/` and `tests/fraud/`, the app shell split from the fraud routes ([fraud move notes](next-action-fraud-move-notes.md)) | None (the branch starts at `cd83212`) |
| `a5aeb81` | `track/na-writeback` (`33765b9`) | `lab/writeback/` and `tests/core/test_writeback_*` ([write-back notes](next-action-writeback-notes.md)) | `tests/core/conftest.py`, add/add |
| `07cb465` | `track/na-map` (`c2b70af`) | `lab/mapping/`, `lab/gnn/`, page 10, the pack on them, four next-action settings ([map notes](next-action-map-notes.md)) | None |
| `bb3c478` | `track/na-ui` (`a27bac6`) | The Next action screen in `app/src/` (the branch starts at `8d11785`, two commits before the carve) | None |

## Each conflict, and each file both sides touched

- **`tests/core/conftest.py`** (add/add). The fraud move's file is one import: the fraud fixtures the core's tests borrow
  (`fixture_run`, `fixture_store_path`, `live_neo4j`, `truth` from `tests/fraud/conftest.py`). The write-back's file is
  its own fixtures, every one named `wb_*`, and the stand-ins `FakeRelate` and `FakeSession`. Combined: the write-back's
  file whole, the fraud move's sentence at the head of its docstring, and its import line among the first-party imports.
  No fixture name meets another.
- **`lab/settings.py`** (merged without a conflict). The fraud move's three headers and its `factors_file` and
  `policy_file` defaults (`None`, meaning the files in `lab/packs/fraud/factors/`) are kept; the map's four fields
  (`LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER`, `_MAP_MIN_DIST_2D`, `_MAP_SPREAD_2D`, `_MAP_SPREAD_RADIUS`) sit under the
  next-action header, where the map put them.
- **`app/src/api/mock.ts`** (merged without a conflict). The fraud move's module paths
  (`lab.packs.fraud.scoring.velocity:score`, `lab/packs/fraud/factors/...`) and the screen's routing line for
  `/api/next-action` are both there.
- **`architecture-docs/README.md`**, **page 09**, **`lab/packs/next_action/__init__.py`** (merged without a conflict):
  every side's lines are there. Page 07 was touched by no track.
- **`pyproject.toml`, `uv.lock`**: only the fraud move changed `pyproject.toml` (the wheel's packages are `lab` and
  `examples`); no track changed `uv.lock`. `uv lock --check` passes; no version moved.

## The edits beyond the conflict

- **`tests/core/test_import_direction.py`.** The fraud move already made the clean core all of `lab/` but the packs'
  folders (`CLEAN_CORE = ("lab/",)`), so `lab/writeback/`, `lab/mapping/` and `lab/gnn/` were scanned from the moment
  they landed, and none imports a pack or anything fraud-bound. The edit adds the three folders to the list the test
  checks is not empty, so a scan that missed them would fail rather than pass. Nothing was loosened. (The write-back
  notes' last section says the scan did not reach `lab/writeback/`; that was true on its branch, before the fraud move.)
- **`lab/README.md`**: the rows the write-back and map notes wrote, `writeback/` and `mapping/`, `gnn/`, with their tests
  named in the fraud move's `core/...` form.
- **`tests/README.md`**: two rows for the core's map, GNN and write-back tests, and the live paragraph names the third
  live suite (`core/test_writeback_engine_live.py`, `LAB_TEST_WRITEBACK_NEO4J_BOLT_PORT` and `_HTTP_PORT`, 31697 and
  31484); "the two live suites" is now three. The map notes held its row back because the fraud move reshapes `tests/`.

## Verification

On the merged branch (`bb3c478` with the edits above), one machine, one run each; the live suites one after another.

| Check | Result line | Wall time |
|---|---|---|
| `uv run ruff check lab tests tools examples` (no top-level `generator/` is left) | All checks passed! | 1 s |
| `uv lock --check` | Resolved 111 packages in 7ms | 1 s |
| `uv run pytest -q` | 1033 passed, 2 skipped, 54 deselected, 5 warnings in 1074.72s | 1,089 s |
| The fraud live suite, own Neo4j on 27697 and 27484: `pytest -q -m live --ignore=tests/next_action --ignore=tests/core/test_writeback_engine_live.py --deselect tests/fraud/test_generator.py::test_import_script_seeds_a_real_neo4j` | 34 passed, 915 deselected in 414.70s | 426 s |
| The next-action live suite, own Neo4j on 28697 and 28484: `pytest -q -m live tests/next_action` | 12 passed, 125 deselected in 357.15s | 369 s |
| The write-back engine's live test, own Neo4j on 31697 and 31484: `pytest -q -m live tests/core/test_writeback_engine_live.py` | 3 passed in 114.24s | 122 s |
| `npm ci` in `app/` (no `node_modules` before) | added 182 packages in 38s | 43 s |
| `npm run typecheck` | clean (`tsc -b --noEmit`, no output) | 27 s |
| `npm test` | Test Files 16 passed (16), Tests 319 passed (319), Duration 151.97s | 160 s |
| `uv run python tools/check_docs.py` | mermaid blocks: 10, problem files: 0 | 2 s |
| The fraud move's score script, the staged account, alert and community tables of a scored fixture run | the same hashes as the fraud move's before (`cd83212`) and after captures, byte for byte | 29 s |

The counts add up with nothing overlapping: 904 (the fraud move) + 72 (the write-back's unit tests) + 57 (the map's,
49 in `tests/core/` and 8 in `tests/next_action/`) = 1,033; deselected 51 + the write-back's 3 live = 54. The app: 294
(the fraud move) + 25 (the screen: 5 in `App.nextaction.test.tsx`, 20 in `NextAction.test.tsx`) = 319; the screen test
with the 8 s wait passed. The fraud live run leaves out `test_import_script_seeds_a_real_neo4j`, as the fraud move's did:
it starts its own containers outside this job's prefix. Each live suite ran on a fresh container, removed after.

## The fraud move's gate, on the merged branch

The fraud move's surface script (in its notes), run on `main` (`8b6408e`, a `git archive` of it, imported ahead of this
branch's package) and on the merged branch:

| `LAB_PACKS` | Route list (order too) | OpenAPI document (sorted, and its path order) | MCP `tools/list` (order too) and the server's instructions |
|---|---|---|---|
| unset, merged branch vs `main` | identical: 26 routes | identical: 19 paths | identical: 9 tools; instructions identical |
| `fraud,next_action`, merged branch vs `main` unset | `main`'s 26 in their order, plus the pack's 6 after them | every key of `main`'s document unchanged; added only the 6 `/api/next-action/` paths and 13 of the pack's schemas | `main`'s 9 tools unchanged and first, then the 6 `next_action_*` tools; instructions identical |

Both captures are also identical, file for file, to the fraud move's own after captures, so the three merges after it
changed nothing an agent or a judge sees. `main`'s capture is identical to the fraud move's before capture at `cd83212`.

## Questions and findings

No conflict forced a choice of behaviour. One question and four findings, none caused by the merge:

1. **A question: `cp .env.example .env` turns the fraud example off.** `.env.example` ships `LAB_PACKS=` (empty), and
   the root README and page 07 tell a judge to copy it to `.env`, which compose hands the lab (`env_file`) and the
   settings read. Since the fraud move, an empty `LAB_PACKS` means no pack at all (the settings' `pack_names`, "Empty
   means none"), where unset means `fraud`. Measured on the merged branch with the surface script and `LAB_PACKS=""`:
   13 routes, 7 OpenAPI paths, 0 MCP tools; a `.env` holding `LAB_PACKS=` alone gives `packs=''`, `pack_names=[]`. On
   `main` that line changed nothing. It is the fraud move's (its branch has it too), not a conflict, so it is left as it
   is. Which should it be: `.env.example` ships `LAB_PACKS=fraud` (one line and its comment, which still says
   "`LAB_PACKS=next_action` adds"), or an empty `LAB_PACKS` means the default? The joiner owns `.env.example` for the
   judge's path; the second answer changes decision 57's wording.
2. `lab/mapping/embed.py` imports `examples.node2vec.example` (inside a function, as the pack did before the map move).
   That is the top-level `examples/` folder, not a pack, and the import-direction test does not look at it; its
   import-time code is torch and PyG only, but its `__main__` block runs the fraud example (`lab.run()`, `risk_embedding`).
   Not a violation, and nothing loosened; whoever owns "the core names no use case" may want the Node2Vec loop to live
   in the core and the example to call it.
3. The write-back's and the map's own boundary tests (`test_writeback_spec.py`, `test_mapping_pipeline.py`) also ban
   `lab.adapters`, `lab.runs` and `lab.pipeline`, which since the fraud move are core (the table adapter, `RunBase`, the
   step loop). Stricter than needed; they pass; left as they are.
4. The screen shows itself when `GET /api/next-action/runs` answers 200. The pack has only `POST` on that path today,
   so with `LAB_PACKS=fraud,next_action` the probe does not get 200 and the screen stays hidden until the joiner serves
   the screen's routes (the joiner's brief, section 3).
5. A `generator/` folder holding only an ignored `__pycache__/` stays in this worktree from before the move; no source,
   nothing tracked, so ruff's paths do not name it.

## Left for the integrator and the joiner (unchanged from the tracks' notes)

- Page 08: the decisions proposed in the [fraud move](next-action-fraud-move-notes.md) (four), [write-back](next-action-writeback-notes.md)
  (one) and [map](next-action-map-notes.md) (three) notes, to be numbered.
- Page 07: the fraud move's generator commands and settings rows, and the map's two settings rows.
- Page 99 and the root README: the fraud move's rows and layout, the write-back engine built, maps and GNNs as core
  capabilities.
- Page 01, "Where it lives": the write-back notes' line for `lab/writeback/`.
- The next-action pack's docstrings that still say `LAB_PACKS=next_action`, and the comments naming `generator/` and
  `lab/contracts/graph.py` (the fraud move notes list them; the joiner owns the pack).
- `app/src/screens/Models.tsx`: `FACTOR_FILE` still reads `factors/factors.yaml` (fraud move notes).
