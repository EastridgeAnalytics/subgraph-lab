# The fraud move: the fraud example becomes a pack

6 December 2026, on the `track/na-fraud` branch, after the carve ([next-action-carve-notes.md](next-action-carve-notes.md)).
A move, not a rewrite: the fraud example's code goes under `lab/packs/fraud/` with `git mv`, the core keeps the generic
parts of the files that held both, and every route, tool, screen, command and score is as it was. This file holds what
the integrator owns: the decisions proposed for [08](../08-decisions.md) and the edits for pages
[07](../07-what-runs-where.md), [99](../99-build-status.md) and the [root README](../../README.md), which this branch
does not touch.

## The generator

`generator/` is now `lab/packs/fraud/generator/`, and its commands are `python -m lab.packs.fraud.generator` and
`python -m lab.packs.fraud.generator.load`. `compose.yaml` (the `generate` command, the `seed` and `seed-schema` mounts),
the `Dockerfile` (no `COPY generator/` line: it travels with `lab/`), `pyproject.toml` (the wheel's packages are `lab` and
`examples`), the CI ruff paths, `.env.example`, `CLAUDE.md`, `tools/measure.py`, page 97 and the about page's figures
(`demo/about/figures.js`, `about.html` rebuilt with `demo/build_about.py`) say so.

For the integrator:

- 07, the compose table: `generate` runs `python -m lab.packs.fraud.generator`; `seed` runs
  `lab/packs/fraud/generator/import.sh`; `seed-schema` runs `cypher-shell -f lab/packs/fraud/generator/schema.cypher`;
  the Aura paragraph's command is `docker compose run --rm lab python -m lab.packs.fraud.generator.load`.
- 08, decision 52's text: `python -m lab.packs.fraud.generator.load`.
- 99, row 2: the generator's folder is `lab/packs/fraud/generator/`.
- Root README: the "demo bank" row's folder is `lab/packs/fraud/generator/`; the Aura command is
  `docker compose run --rm lab python -m lab.packs.fraud.generator.load`.

## The factor files

`factors/` is now `lab/packs/fraud/factors/`. `LAB_FACTORS_FILE` and `LAB_POLICY_FILE` keep their names; unset, they mean
the shipped files beside the pack (`lab/packs/fraud/files.py` resolves them, as the next-action pack resolves its
scorecard), so the lab finds them from any working folder. The Dockerfile still sets both, to the new paths. The
`/api/models` answer follows the files: a Cypher factor's `code_path` and `/api/models/{name}/source`'s `path` say
`lab/packs/fraud/factors/<file>.cypher` where they said `factors/<file>.cypher`.

For the integrator:

- 07, the settings table, if it lists them: `LAB_FACTORS_FILE` and `LAB_POLICY_FILE` default to the files in
  `lab/packs/fraud/factors/`.
- The root README's line "Nothing in the loop is specific to fraud except `factors.yaml` and the generator" can name
  `lab/packs/fraud/`, which now holds both and the rest of the example.
- `app/src/screens/Models.tsx` shows the constant `FACTOR_FILE = "factors/factors.yaml"` in the Models screen's text.
  This branch may not touch that screen (another builder is changing `app/src/`); it should read
  `lab/packs/fraud/factors/factors.yaml`.

## The fraud example is a pack

`LAB_PACKS` defaults to `fraud`, and `KNOWN` in `lab/packs/__init__.py` has `fraud` and `next_action`. The registry is the
one core module that loads a pack (`importlib`); `tests/core/test_import_direction.py` now holds the whole core to that: no
module under `lab/` but the packs' folders imports a pack by name, and none but the registry imports dynamically.

The default pack is the first pack on whose package says `LAB_RUNS = True`; only the fraud example's does. Its runs are
the lab's own: `lab.Run` and `lab.run()` (a lazy `lab.__getattr__`, so `import lab` loads no pack), `lab.api.ops.load_run`
and `view_run`, the worker's runner, `python -m lab run` (`run_file`) and `python -m lab push` (`api.push_cli`), all
through `lab.packs.default_hook(module, name)`, looked up when called so a test can patch the pack's module. With no
such pack on (`LAB_PACKS=next_action`), those answer 409 with "add fraud to LAB_PACKS", and the core's seven routes and
the other packs' tools are all there is (`tests/next_action/test_pack_switch.py`, a new test).

Where the routes go. The fraud example's thirteen routes are made by the app (`register(app, state)`), taken off its
route list and put back in two places by `lab.packs.default_routes`: those on the lab as a whole after the connection
routes, those under `/api/runs/{run_id}/` after the core's run routes. That is where the lab has always listed them, so
the route list, the OpenAPI document (its path order too), the MCP `tools/list` (the default pack's tools first, then
each other pack's) and the server's instructions (the default pack's `INSTRUCTIONS`) come out identical, with
`LAB_PACKS` unset and with `fraud,next_action`.

What moved where:

| Was | Now |
|---|---|
| `lab/scoring/`, `lab/slice/`, `lab/summaries/` | `lab/packs/fraud/scoring/`, `slice/`, `summaries/` |
| `lab/adapters/` but `tabular.py` | `lab/packs/fraud/adapters/`; the core's `lab/adapters/` keeps the table adapter |
| `lab/contracts/recipe.py`, `graph.py`, `factors.py`, `evidence.py` | `lab/packs/fraud/contracts/` |
| `lab/contracts/api.py`: the fraud models and 13 route rows | `lab/packs/fraud/contracts/api.py`; the core keeps `Health`, `ConnectTest`, `ConnectResult`, `RunStarted`, `RunsList`, `PushRequest`, `PushResult`, `GraphNode`, `GraphEdge`, `ShowCode` and 7 rows |
| `lab/contracts/tools.py`: the nine tools and their models | `lab/packs/fraud/contracts/tools.py`; the core keeps `RunIn`, `RunStatusIn`, `ApplyPushIn` |
| `lab/contracts/staged.py`: `StagedKind` | `lab/packs/fraud/contracts/staged.py`, with `staged_errors(df, key)`; the core's is `staged_errors(df, key, prefix)` |
| 46 of the 63 schema files | `lab/packs/fraud/contracts/schemas/` (byte for byte), written by `python -m lab.packs.fraud.contracts.export`; `tools/export_schemas.py` writes the core's 17 |
| `lab/runs.py`: `Run`, `run()`, the facade and `create` | `lab/packs/fraud/run.py` (with `RunView`, the example's read-only view with its recipe); the core keeps `RunBase` |
| `lab/pipeline.py`: `STEPS`, `wanted`, `_models`, `_do`, `resume`, `run_recipe` | `lab/packs/fraud/pipeline.py` (and `run_file` for the CLI); the core keeps `run_steps`, the generic loop |
| `lab/api/app.py`: the thirteen fraud routes | `lab/packs/fraud/api/routes.py` |
| `lab/api/ops.py`: start, slice, estimate, review, disposition, egress, search, score, explain, describe, diff | `lab/packs/fraud/api/ops.py`; the core keeps the run id, `LabState`, opening a run, the manifests, resume, run status, `push`, `request_push`, `require_fresh_review` |
| `lab/api/mcp_tools.py`: `INSTRUCTIONS` and the nine tools' calls | `lab/packs/fraud/api/mcp_tools.py`; the core keeps `build_mcp` and `_tool` |
| `lab/api/results.py`, `lab/api/push_cli.py` | `lab/packs/fraud/api/` (the results' `_ROOT` is `parents[4]`) |

`lab/api/push_cli.py` was not on the brief's list. It reads the fraud example's `Review` and `Delta` and words the review
in its terms, so the core could not keep it without importing the example; it moved whole, and `python -m lab push`
reaches it through the registry.

One number changes on a new run: the factor file's version. `factors.yaml` names its Python factor by module, and that
module is now `lab.packs.fraud.scoring.velocity:score`, so the file's hash, which is its version when it has none, is
`d7c609cf8abd` where it was `5ee2c02f7b2b`. Every staged score, alert and community is as it was. The recorded demo
manifests (`demo/manifest.json`, `demo/agent/`) keep the old version, which is what that run used.

### Decisions proposed for 08

For whoever numbers them; this branch does not edit 08.

> **The fraud example is a pack, on by default.** It lives in `lab/packs/fraud/` and `LAB_PACKS` defaults to `fraud`;
> `LAB_PACKS=fraud,next_action` adds the next-action pack. The first pack on whose package says `LAB_RUNS = True` (the
> fraud example) is the default pack: its runs are the lab's own (`lab.Run`, `/api/runs`, the worker, `python -m lab run`
> and `push`), its routes go where the lab has always listed them, around the core's run routes, and its MCP tools and
> instructions come first.

> **The core names no use case.** Nothing under `lab/` but `lab/packs/<name>/` imports a pack by name; the registry in
> `lab/packs/__init__.py` is the one module that loads one, with `importlib`, and the only one that imports dynamically.
> `tests/core/test_import_direction.py` holds the line.

> **The generator command is `python -m lab.packs.fraud.generator`** (and `.load`), with no top-level stub.

> **The factor files live in `lab/packs/fraud/factors/`.** `LAB_FACTORS_FILE` and `LAB_POLICY_FILE` keep their names and,
> unset, mean the shipped files there.

### For the integrator: 07, 99 and the root README

- 07, the settings table: `LAB_PACKS` defaults to `fraud`; `fraud,next_action` adds the next-action pack. One settings
  class, its fields under three headers in `lab/settings.py`: the core, the fraud example, the next-action example.
- Wherever the next-action pack is switched on: `LAB_PACKS=next_action` alone now turns the fraud example off. A `.env`
  written from the old instructions with `LAB_PACKS=next_action` gives a lab with no fraud routes or tools.
- 99: the fraud example's rows can name `lab/packs/fraud/`; the packs row can say the fraud example is a pack, on by
  default.
- Root README, the layout: `lab/` is the core, `lab/packs/fraud/` the fraud example (with `generator/` and `factors/`),
  `lab/packs/next_action/` the next-action pack; `examples/` stays at the top.

### Left as they are, for whoever owns them

- `lab/contracts/manifest.py` names the fraud example's steps in `STEP_ORDER` (the default for a manifest's `steps`) and
  carries `model_hash` and `factor_version`. Changing them changes stored manifests and both examples' schemas.
- The next-action pack's own docstrings say it is "off unless `LAB_PACKS=next_action`" (its `__init__.py`,
  `api/routes.py`, `api/mcp_tools.py`, `contracts/api.py`), and two comments name `generator/` and
  `lab/contracts/graph.py` (`contracts/graph.py`, `sim/loader.py`). This branch may not edit that pack.
- In `app/src/` this branch changed only the module-path strings it was given. Comments that name old paths stay:
  `api/types.ts` (`lab/contracts/api.py`), `components/code.ts` line 2 and `state/run.tsx` (`lab/contracts/recipe.py`),
  `components/ScoreParts.tsx` (`lab/contracts/factors.py`); and the Models screen's `FACTOR_FILE` above.

## The tests

`tests/core/` holds the core's tests: `test_loader`, `test_relate_server`, `test_install_relate`, `test_check_docs`,
`test_agent_runner`, `test_live_smoke`, `test_common`, `test_import_direction` and the core half of `test_contracts`
(the core's 17 schemas, the staged-table check with its prefix, the manifest). `tests/fraud/` holds the fraud example's,
with `fixtures/` and `push_helpers.py`, and the other half of `test_contracts` (its tools, routes, recipe and factor
files, and its own 46 schemas). `test_common`, `test_indexes`, `test_delta` and `test_push` were not split: each mixes a
few generic tests into fraud ones that share their fixtures, so `test_common` went whole to `core/` and the other three
whole to `fraud/`. The root `tests/conftest.py` keeps only the fresh data folder; `tests/fraud/conftest.py` has the
fixture graph, a run on it, the ground truth, the live Neo4j and the data folder with the shipped factor files named,
and `tests/core/conftest.py` and `tests/acceptance/conftest.py` import the ones they use.

`tests/acceptance/` stays where it is. The root README links it (`tests/acceptance/`), that page is the integrator's,
and `tools/check_docs.py` fails on the broken link the move would leave. Moving it to `tests/fraud/acceptance/` is one
`git mv`, its `conftest.py` dropped, `REPO` one `parents` further up in its four files, and the README link, pages 97
and 98, `tests/README.md` and `tools/measure.py` in the same commit.

Three tests are new: the core without the fraud example (`test_pack_switch.py`), the fraud example's schemas on disk, and
its `staged_errors` with the `risk_` prefix (`tests/fraud/test_contracts.py`). One test is renamed
(`test_off_by_default_nine_tools_and_no_pack_route` is `test_by_default_the_fraud_example_alone_nine_tools_and_no_next_action_route`),
and two parameter ids of `test_models_source_shows_each_entrys_code` carry the new paths of the files they read.

## How the move was checked

Before is `cd83212` (the carve), after is this branch's last commit. Each gate's result line and wall time are in the
report this branch was handed back with; the short of it:

| Gate | Before | After |
|---|---|---|
| `ruff check` | clean (`lab tests tools generator examples`) | clean (`lab tests tools examples`, the CI path list) |
| `pytest -q` | 901 passed, 2 skipped, 51 deselected | 904 passed, 2 skipped, 51 deselected: the three new tests above |
| `pytest -q -m live --ignore=tests/next_action` | 34 passed | 34 passed |
| The surface, with `LAB_PACKS` unset and with `fraud,next_action` | | the OpenAPI document (sorted, and its path order), the route list in order, the MCP `tools/list` in order and the server's instructions: no difference |
| The staged account, alert and community tables of a scored fixture run | | the same hashes |
| `npm run typecheck`, `npm test` | clean, 294 passed | clean, 294 passed |
| `tools/check_docs.py` | 0 problem files | 0 problem files |
| The image | | builds; `relate --version`, the licence check and `python -m lab.packs.fraud.generator --help` pass |

The live run left out `tests/fraud/test_generator.py::test_import_script_seeds_a_real_neo4j`, before and after: it
starts its own containers named `sgl-1a-*`, outside this branch's container prefix. Its unit neighbours check the paths
it reads (`import.sh`, `schema.cypher` and the compose mounts).

The two scripts behind the surface and score rows, run from the repo root with `uv run python`, before and after:

```python
"""Dump the judge-facing surface of the lab: app.openapi() as sorted JSON, the route list (class, methods, path) in
registration order, the OpenAPI paths in document order, and the MCP initialize instructions plus tools/list (name,
description, input schema, output schema) in order, served over streamable HTTP as an agent sees them.

    uv run python surface.py OUT_DIR LAB_PACKS_VALUE|-
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

out = Path(sys.argv[1])
packs = sys.argv[2]
out.mkdir(parents=True, exist_ok=True)
os.environ["DO_NOT_TRACK"] = "1"
os.environ["LAB_DATA_DIR"] = tempfile.mkdtemp()
if packs == "-":
    os.environ.pop("LAB_PACKS", None)
else:
    os.environ["LAB_PACKS"] = packs

import uvicorn  # noqa: E402
from mcp import Client  # noqa: E402

from lab.api.app import create_app  # noqa: E402
from lab.api.ops import LabState  # noqa: E402
from lab.api.worker import Worker  # noqa: E402

app = create_app(state=LabState(worker=Worker()), supervise=False, app_dist=Path(tempfile.mkdtemp()))
(out / "openapi.json").write_text(json.dumps(app.openapi(), indent=1, sort_keys=True), encoding="utf-8")
(out / "openapi_paths_order.txt").write_text(
    "\n".join(f"{p} {list(v)}" for p, v in app.openapi()["paths"].items()) + "\n", encoding="utf-8")
routes = [f"{type(r).__name__} {sorted(getattr(r, 'methods', None) or [])} {getattr(r, 'path', '')} "
          f"{getattr(r, 'name', '')}" for r in app.routes]
(out / "routes.txt").write_text("\n".join(routes) + "\n", encoding="utf-8")

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
end = time.monotonic() + 20
while not server.started and time.monotonic() < end:
    time.sleep(0.05)


async def go():
    async with Client(f"http://127.0.0.1:{port}/mcp") as client:
        listed = (await client.list_tools()).tools
        info = client.server_info
        init = {"instructions": client.instructions,
                "server_info": info.model_dump(mode="json") if hasattr(info, "model_dump") else repr(info)}
        return listed, init


try:
    listed, init = asyncio.run(go())
finally:
    server.should_exit = True
    thread.join(15)

tools = [t.model_dump(mode="json", by_alias=True) for t in listed]
(out / "mcp_tools.json").write_text(json.dumps(tools, indent=1, sort_keys=True), encoding="utf-8")
(out / "mcp_tool_order.txt").write_text("\n".join(t["name"] for t in tools) + "\n", encoding="utf-8")
(out / "mcp_init.json").write_text(json.dumps(init, indent=1, sort_keys=True, default=repr), encoding="utf-8")
print(f"{len(routes)} routes, {len(app.openapi()['paths'])} openapi paths, {len(tools)} tools -> {out}")
```

```python
"""Run the fraud pipeline's score step offline on the fixture graph (as tests/test_api.py's scored_template does: the
fixture store stands in for the pull, then run.score() for real, staging into the push store), with a fixed run id,
and hash the staged account, alert and community tables (sorted). Columns that hold the wall clock are dropped.
Factor and policy files come from the settings' defaults (no LAB_FACTORS_FILE), so the default path is checked too.

    cd REPO && uv run python scores.py OUT_FILE
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["DO_NOT_TRACK"] = "1"
for name in ("LAB_FACTORS_FILE", "LAB_POLICY_FILE", "LAB_RUN_ID", "ANTHROPIC_API_KEY", "LAB_PACKS"):
    os.environ.pop(name, None)
tmp = Path(tempfile.mkdtemp())
data = tmp / "data"
data.mkdir()
os.environ["LAB_DATA_DIR"] = str(data)
sys.path.insert(0, os.getcwd())

import polars as pl  # noqa: E402

import lab  # noqa: E402

try:
    from lab.packs.fraud.contracts.recipe import Recipe
except ImportError:
    from lab.contracts.recipe import Recipe
try:
    from tests.fraud.fixtures.graph_loader import build_fixture_store
except ImportError:
    from tests.fixtures.graph_loader import build_fixture_store

store = tmp / "fixture"
build_fixture_store(store)
RUN_ID = "run-20261206T000000Z-fixed1"
out_lines = []
for models in (["communities"], ["communities", "velocity"]):
    run = lab.Run.create(Recipe(models=models), data_dir=data, run_id=RUN_ID)
    shutil.copytree(store, run.paths.store)
    run.manifest.finish("pull", {"nodes": 1})
    run.save()
    counts = run.score()
    run.close()
    out_lines.append(f"models={models} counts={json.dumps(counts, sort_keys=True)}")
    for kind, key in (("account", "account_id"), ("alert", "alert_key"), ("community", "community_key")):
        files = sorted((run.paths.staged).glob(f"{kind}-*.parquet"))
        if not files:
            out_lines.append(f"  {kind}: no staged table")
            continue
        df = pl.concat([pl.read_parquet(f) for f in files], how="diagonal_relaxed")
        clock = [c for c in df.columns if c.endswith("_at") or c == "created_at"]
        df = df.drop(clock).sort(key)
        cols = sorted(df.columns)
        df = df.select(cols)
        h = hashlib.sha256(df.write_ndjson().encode()).hexdigest()
        out_lines.append(f"  {kind}: rows={df.height} cols={len(cols)} dropped={clock} sha256={h}")
        for c in cols:
            hc = hashlib.sha256(df.select(c).write_ndjson().encode()).hexdigest()[:16]
            out_lines.append(f"    {c} {hc}")
    shutil.rmtree(run.paths.root)
Path(sys.argv[1]).write_text("\n".join(out_lines) + "\n", encoding="utf-8")
print("\n".join(line for line in out_lines if not line.startswith("    ")))
```
