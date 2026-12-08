# tests

The tests follow the code: `core/` for the lab's core, `fraud/` for the fraud example, `next_action/` for the next-action
pack, and `acceptance/` (the fraud example's walk through A1 to A11). `conftest.py` here holds what every suite shares (a
fresh data folder per test); `fraud/conftest.py` holds the fraud example's fixture graph, a run on it and the live Neo4j,
which `core/` and `acceptance/` borrow (their `conftest.py`).

To set up: `uv sync`, then `uv run python tools/install_relate.py` for the Relate CLI. `uv run pytest -q` runs the
default suite, and `npm test` in `app/` runs the app's tests.

| Where | Runs on | Command |
|---|---|---|
| `core/`, `fraud/` | The fraud example's fixture graph in `fraud/fixtures/`: 200 accounts, 2,000 payments, a mule ring, a structuring ring and one look-alike family. Deterministic | `uv run pytest -q` |
| `core/test_mapping_*`, `core/test_gnn_*` | The core's map and GNN on synthetic data, the tree's node names, and the scikit-learn internals the tree reads | `uv run pytest -q tests/core` |
| `core/test_import_direction.py` | The core imports no pack and no model example; the packs never import each other. A static scan of every module under `lab/` | `uv run pytest -q tests/core` |
| `core/test_writeback_*` | The write-back engine on real Relate push stores, with stand-ins for `relate push` and the master graph's Bolt session (`core/conftest.py`, every fixture named `wb_*`); its live module has its own Neo4j, below | `uv run pytest -q tests/core` |
| `-m live` | A throwaway Neo4j, `neo4j-test` in compose, which the tests wipe. Never the bundled demo Neo4j. The generator's live test starts its own on 37687 and 37474; set `SGL_1A_BOLT_PORT` and `SGL_1A_HTTP_PORT` when those are taken | `docker compose --profile test up -d neo4j-test`, then `uv run pytest -q -m live` |
| `acceptance/` | A1 to A11 from [88](../architecture-docs/88-product-requirements.md) | See below |
| `next_action/` | The next-best-action pack ([09](../architecture-docs/09-next-best-action.md)) on its simulator's `small` size, in the default run. The map and pipeline tests run there too; its live tests have their own Neo4j, below | `uv run pytest -q tests/next_action` |

The three live suites never share a database. The payments suite reads `LAB_TEST_NEO4J_BOLT_PORT` and `LAB_TEST_NEO4J_HTTP_PORT`
(defaults 27697 and 27484, the compose `neo4j-test`). The pack's three live modules read `LAB_TEST_NEXT_ACTION_NEO4J_BOLT_PORT`
and `LAB_TEST_NEXT_ACTION_NEO4J_HTTP_PORT` (defaults 28697 and 28484) and never the payments ones. The write-back engine's
live module, `core/test_writeback_engine_live.py`, reads `LAB_TEST_WRITEBACK_NEO4J_BOLT_PORT` and
`LAB_TEST_WRITEBACK_NEO4J_HTTP_PORT` (defaults 31697 and 31484), and its docstring has its commands. Each wipes every node and
constraint it is pointed at, so each refuses a host that is not local. For the pack, start a throwaway Neo4j on those ports,
with the password in `NEO4J_PASSWORD`:

```
docker run -d --name sgl-na-test -p 127.0.0.1:28697:7687 -p 127.0.0.1:28484:7474 -e NEO4J_AUTH=neo4j/<password> neo4j:2026.08.1
NEO4J_PASSWORD=<password> uv run pytest -q -m live tests/next_action
docker rm -f -v sgl-na-test
```

In `acceptance/`: `test_acceptance.py` runs the tests that fit pytest; `a1_walk.py` walks a clean clone from
`docker compose up` to a reviewed push with Chromium and times it; `check_measured.py` is A8, every number on
[98](../architecture-docs/98-measured.md) has its record in `measured/`; `loop.py` runs the whole loop from compose
up to a verified `LabRun` in Neo4j, and ran after every merge. A7 on Aura runs when `.env` points at an empty Aura
instance and `LAB_AURA_ACCEPTANCE=1` is set: it loads the seed there and loads it again expecting nothing new.

`fraud/fixtures/make_fixture.py` rewrites the fixture. Run it again and the CSVs are byte-identical.
