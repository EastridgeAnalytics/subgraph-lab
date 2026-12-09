# 07 · What runs where

One image for the lab, which also serves the current run's store through Relate, and an optional bundled Neo4j
for anyone without an Aura account. The same image carries both worked examples; `LAB_PACKS` says which are on.

```mermaid
flowchart LR
  subgraph compose["docker compose"]
    subgraph labc["lab · one container"]
      api["The lab<br/>Python 3.12 · FastAPI · the built app · the lab's MCP tools<br/>port 8000"]
      serve["relate serve --read-only=live<br/>the current run's store<br/>Bolt 7687 · HTTP 7474 · MCP 7475"]
    end
    gen["generate<br/>the demo bank's CSVs · profile local"]
    seed["seed<br/>neo4j-admin import · profile local"]
    naseed["next-action-seed<br/>the conversations, beside the bank<br/>compose.next-action.yaml"]
    neo4j["neo4j:2026.08.1 community<br/>profile local · Bolt 17687 · HTTP 17474"]
    vol[("Named volume<br/>run stores · push stores · manifests")]
  end
  aura[("Neo4j Aura<br/>NEO4J_URI in .env")]
  api --> vol
  serve --> vol
  api -->|"pull, push"| aura
  api -.->|"profile local"| neo4j
  gen --> seed --> neo4j
  naseed -.->|"only with the override"| neo4j
```

## What it needs

Numbers are from [98](98-measured.md).

| What | Needs |
|---|---|
| Docker | Docker running, with Compose. Built and tested on Docker 29 with Compose 5 (Docker Desktop on Windows 11), and built in CI on Linux. If the build cannot download Relate, [Three ways to run](#three-ways-to-run), below, shows how to build from a copy downloaded on the host |
| Disk | 5.34 GB for the lab's image once built (both examples, measured 7 December), plus Neo4j's own image for the bundled graph |
| Memory | On the 1M graph the first pass peaked at 2.2 GB and Relate's server at 674 MB. The demo seed needs less |
| Ports | 8000 for the lab; 7687, 7474 and 7475 for Relate; 17687 and 17474 for the bundled Neo4j. All on 127.0.0.1, and each is a setting in `.env` |
| Time | The first image build took 383 s from a clean clone on 16 November, and 860 s on 7 December with both examples and the map libraries, on a busy machine. After it, `compose up` to a reviewed push took 160 s |
| Telemetry | The lab's containers set `DO_NOT_TRACK=1`, so Relate sends no usage metrics from them. The standalone `relate` CLI sends anonymous metrics by default: set `DO_NOT_TRACK=1` or run `relate telemetry off` |

## Services

| Service | What it is | Ports and profiles |
|---|---|---|
| `lab` | Python 3.12, FastAPI, Relate's library and the checked `relate` binary, PyTorch 2.12 and PyG on CPU, scikit-learn and umap-learn for maps, the built React app, the lab's MCP server. It runs one `relate serve --read-only=live` for the current run's store and restarts it when a new run starts | 8000, plus 7687, 7474 and 7475 for Relate. All published on 127.0.0.1 only |
| `generate` | The lab image running `python -m lab.packs.fraud.generator` once: the demo bank's import CSVs, `ground_truth.parquet` and `generator.json`, written to a volume. `LAB_SEED_SIZE` picks `small` or `1m`, `LAB_SEED` the seed | Profile `local` |
| `seed` | `lab/packs/fraud/generator/import.sh`: `neo4j-admin database import full` of those CSVs into the Neo4j data volume, once, before Neo4j first starts. A marker file on the volume makes every later start a no-op | Profile `local` |
| `neo4j` | `neo4j:2026.08.1` community with the seed | 17687, 17474. Profile `local` |
| `neo4j-test` | A second `neo4j:2026.08.1` for live tests only, in memory; the tests wipe it | 27697, 27484. Profile `test` |
| `seed-schema` | `cypher-shell -f lab/packs/fraud/generator/schema.cypher` once the bundled Neo4j is healthy: a uniqueness constraint on each node key, `IF NOT EXISTS` | Profile `local` |
| `next-action-seed` | Only with `compose.next-action.yaml`. After `seed-schema`: `python -m lab.packs.next_action generate --size ${LAB_NEXT_ACTION_SEED_SIZE:-default} --seed ${LAB_NEXT_ACTION_SEED:-42} --out /import`, then `load --frames /import` with `LAB_NEXT_ACTION_SEED_ALONGSIDE=fraud`, into the bundled Neo4j beside the bank. The frames stay on a volume the lab reads read-only as its answer key | Profile `local` |

Volumes are named, not bind mounts. No Relate server image is published, so the lab carries the binary itself
(decision 21 on [08](08-decisions.md)).

## The compose files

| File | What it is |
|---|---|
| `compose.yaml` | The lab, and with `--profile local` the bundled Neo4j and the demo bank. The fraud example alone, as `.env.example` ships it |
| `compose.next-action.yaml` | An override for the judges' path to the second example: `docker compose -f compose.yaml -f compose.next-action.yaml --profile local up --build`. It sets `LAB_PACKS=fraud,next_action` and `LAB_NEXT_ACTION_ANSWERS=/import` on the lab and adds `next-action-seed`. A profile cannot change a service's environment, so it is a file, not a profile ([09](09-next-best-action.md), "A judge's path") |

## Three ways to run

```
cp .env.example .env     # NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD, NEO4J_DATABASE
docker compose up --build   # the main path: your Aura instance
```

An empty Aura instance gets the demo bank from `docker compose run --rm lab python -m lab.packs.fraud.generator.load`,
after `docker compose build lab`. It writes the generator's CSVs over Bolt as the same graph the bundled import makes,
merging on each key, and it refuses a database that holds anything but this seed (decision 52). On Aura Free the
database is named after the instance, not `neo4j`; the loader says which one it is. Measured on Aura Free on
7 December 2026: [98](98-measured.md).

```
docker compose --profile local up --build     # plus the bundled Neo4j and the demo bank
docker compose -f compose.yaml -f compose.next-action.yaml --profile local up --build     # and next action beside it
```

`compose.yaml` fixes the project name, `subgraph-lab`, and the image tag, `subgraph-lab:dev` unless `LAB_IMAGE`
names another, so every clone on a machine shares them. Without `--build`, `up` runs whatever image has that tag,
which may come from older code; with it, the image comes from the folder it runs in, and the layers it already has
are reused. A second clone sets `COMPOSE_PROJECT_NAME`, `LAB_IMAGE` and its own ports in `.env`, which overrides the
file's name and gives it its own Neo4j, runs and image. Or the first comes down with
`docker compose --profile local down -v`, which deletes its graph and its runs. The A1 walk does the first with `-p`
(decision 53).

The image build downloads Relate's Linux binary from its GitHub release. Where the build cannot reach GitHub but
the host can (some Docker Desktop networks and proxies), download the same file on the host and build from it.
The Dockerfile checks its SHA-256 either way, and `vendor/` is ignored by git:

```
curl -L -o vendor/relate-linux-amd64 https://github.com/relatedb/relate/releases/download/v1.6.0/relate-linux-amd64
RELATE_SRC=vendor/relate-linux-amd64 docker compose --profile local up --build      # PowerShell: $env:RELATE_SRC=...
```

## Settings

Every setting lives in `lab/settings.py` and `.env.example`, under three headers as in `lab/settings.py`: the core,
the fraud example, the next-action example. The judgment numbers are settings too, so none sits inline in code.

### The core

| `.env` | Default | What it does |
|---|---|---|
| `NEO4J_URI` · `NEO4J_USERNAME` · `NEO4J_PASSWORD` · `NEO4J_DATABASE` | The bundled Neo4j | The master graph, for the Bolt driver |
| `NEO4J_QUERY_URI` | Derived from `NEO4J_URI` | The `http(s)` Query API that `relate pull` and `relate push` use. Set it when Neo4j's ports are not the defaults |
| `LAB_PERSON_CONFIRMS` | On | On, an agent's `apply_push` (or `next_action_apply_push`) asks for the push and sends nothing; a person confirms it in the app or with `python -m lab push RUN_ID --confirm`. Off (`0`), for CI and unattended runs, the tool pushes (decision 54) |
| `LAB_PUSH_BATCH` | 5,000 | Rows per push batch |
| `LAB_LOAD_START_ROWS` | 20,000 | Where the loader starts before it raises or backs off |
| `LAB_KEY_BATCH` | 500 | Keys per Relate statement. Relate 1.0.1's `IN $keys` slows with the square of the list |
| `LAB_PACKS` | `fraud` | The worked examples on, in order. Unset, empty or blank means `fraud`; `fraud,next_action` adds the next-action example's routes, tools and screen ([09](09-next-best-action.md)); `next_action` alone turns the fraud example off (decisions 57 and 76) |
| `LAB_DATA_DIR` | `data` | Run stores, push stores and manifests |
| `LAB_APP_DIST` | `app/dist` | The built app the lab serves at `/`; `/srv/app/dist` in the image |
| `LAB_RELATE_BIN` · `LAB_RELATE_HOST` | `relate` · `127.0.0.1` | The `relate` binary the lab runs, and the address `relate serve` listens on (`0.0.0.0` in the image) |
| `LAB_PORT` · `LAB_RELATE_BOLT_PORT` · `LAB_RELATE_HTTP_PORT` · `LAB_RELATE_MCP_PORT` | 8000 · 7687 · 7474 · 7475 | Host ports for the lab and Relate |
| `LAB_NEO4J_BOLT_PORT` · `LAB_NEO4J_HTTP_PORT` | 17687 · 17474 | Host ports for the bundled Neo4j |
| `DO_NOT_TRACK` | `1` | Relate's telemetry switch. Set in every container and every call |

Compose reads four more from `.env` that the lab never sees: `COMPOSE_PROJECT_NAME` (a second clone's own project),
`LAB_IMAGE` (default `subgraph-lab:dev`: the lab image's tag, so a second clone on one machine builds its own),
`RELATE_SRC` (the Relate binary to build from, above) and `LAB_SEED_SIZE` (`small` or `1m`, for `generate`).

### The fraud example

| `.env` | Default | What it does |
|---|---|---|
| `ANTHROPIC_API_KEY` | Unset | Summaries through the Anthropic API. Unset, the agent or the template writes them ([05](05-summaries.md)) |
| `LAB_MODEL` | `claude-sonnet-5-5` | The model behind summaries |
| `LAB_FACTORS_FILE` · `LAB_POLICY_FILE` | The files in `lab/packs/fraud/factors/` | The factor file and the policy file. Unset, the shipped ones beside the pack, from any working folder (decision 79) |
| `LAB_SEARCH_K` · `LAB_SEARCH_HOPS` | 50 · 1 | Defaults for a search slice; a hop is one account-to-account step (decision 41) |
| `LAB_SLICE_CAP` | 200,000 nodes | The size a search slice refuses to pass |
| `LAB_SUMMARY_COMMUNITIES` · `LAB_SUMMARY_ALERTS` · `LAB_SUMMARY_WORDS` | 20 · 50 · 120 | How many summaries, and how long |
| `LAB_LOUVAIN_RESOLUTION` · `LAB_COMPONENT_MIN` | 1.0 · 30 | Louvain's resolution, and the component size above which Louvain runs |
| `LAB_WEIGHT_DEVICE` · `LAB_WEIGHT_EMAIL` · `LAB_WEIGHT_ADDRESS` · `LAB_WEIGHT_PHONE` · `LAB_WEIGHT_OTHER` · `LAB_WEIGHT_PAYMENT` | 3.0 · 2.0 · 1.5 · 2.0 · 1.0 · 1.0 | Link weights for communities |
| `LAB_SEED` | 42 | The random seed for the generator, Node2Vec and Louvain |
| `LAB_SEED_ALONGSIDE` | Empty | `next_action`: the bank's seed loader also accepts the next-action example's seed and write-backs in the same database (its `NextActionSeed` marker required). Empty: strict, decision 52 (decision 84) |
| `LAB_EMBEDDING_DIM` | 64 | Node2Vec's embedding size, and the vector indexes' dimensions |
| `LAB_SHARED_MAX` | 50 | An identifier shared by more accounts than this links none of them for communities, and is counted |
| `LAB_NEW_ACCOUNT_DAYS` · `LAB_ROUND_THRESHOLD` · `LAB_JUST_UNDER` | 60 · 10,000 · 0.05 | The account summary's phrases: "new account" and "payments just under 10,000" (the share below the round number). "Money in and out within a day" is the factor's own query, with the factor's threshold |
| `LAB_CYCLE_MAX_LENGTH` · `LAB_CYCLE_COUNT_CAP` | 6 · 1,000 | The longest payment cycle looked for, in accounts, and the most cycles counted per community |
| `LAB_VELOCITY_HOLDOUT_DAYS` · `LAB_VELOCITY_MIN_HISTORY_DAYS` · `LAB_VELOCITY_MIN_ACTIVE_DAYS` | 14 · 28 · 3 | The velocity factor: the recent days held out, and the history an account needs to be scored |
| `LAB_SUMMARY_SMALL_GROUP` | 8 | Up to this many members, money between them reads as a household in the template; more reads as a club or a market |
| `LAB_EVIDENCE_TOP_MEMBERS` · `LAB_EVIDENCE_MAX_IDENTIFIERS` · `LAB_EVIDENCE_MAX_IDS` | 5 · 10 · 10 | What an evidence object lists: the top members, the shared identifiers, the evidence ids per factor |
| `LAB_DELTA_SAMPLE` | 1,000 | Accounts sampled from the master graph for the review's delta |
| `LAB_TGN_MAX_ACCOUNTS` | 2,000 | The TGN example's size cap: over this many accounts in the slice (in the run store, with no slice) it trains nothing, writes no scores and says why in the models step's note and the `tgn` factor's reason. Raise it to train TGN on a bigger slice. Its time by slice size is on [98](98-measured.md) |
| `LAB_LPFORMER_MAX_ACCOUNTS` | 2,000 | The LPFormer example's size cap: over this many accounts in the slice (in the run store, with no slice) it builds no graph, writes no scores and says why in the models step's note and the `lpformer` factor's reason. Its time by slice size is on [98](98-measured.md) |

### The next-action example

Every number here is the owner's to set; each is unmeasured until a run says ([09](09-next-best-action.md)).

| `.env` | Default | What it does |
|---|---|---|
| `LAB_NEXT_ACTION_SEED` · `LAB_NEXT_ACTION_CUSTOMERS` · `LAB_NEXT_ACTION_CONVERSATIONS` · `LAB_NEXT_ACTION_DAYS` | 42 · 400 · 700 · 90 | The simulator: its seed, and the `default` size (`small` is 80 and 120) over how many days |
| `LAB_NEXT_ACTION_SEED_ALONGSIDE` | Empty | `fraud`: the next-action seed loader also accepts the bank and its write-backs in the same database. Empty: strict, decision 59 (decision 84) |
| `LAB_NEXT_ACTION_SEED_SIZE` (compose only) | `default` | The size `next-action-seed` generates, with `compose.next-action.yaml` |
| `LAB_NEXT_ACTION_ANSWERS` | Unset | The generator folder whose answer key evaluates a run from Neo4j that names none (the default `--answers`), so a run started from the screen or a tool has a replay. The compose override sets `/import`. A spec's own folder wins |
| `LAB_NEXT_ACTION_EXPLORATION` · `LAB_NEXT_ACTION_MISREAD_RATE` · `LAB_NEXT_ACTION_SURVEY_RATE` | 0.12 · 0.35 · 0.25 | How often the logged agent takes a random allowed action; how often a picture freeze is read as a network drop (P2); the base share who answer the survey |
| `LAB_NEXT_ACTION_THOROUGH_SHARE` · `LAB_NEXT_ACTION_RETURNING_SHARE` · `LAB_NEXT_ACTION_GENERAL_MISREAD` | 0.30 · 0.18 · 0.03 | The share of logged conversations a thorough agent takes (decision 69); the share of the calendar's slots kept for a returning customer; how often an issue other than a freeze is read as some other issue |
| `LAB_NEXT_ACTION_PATIENCE_MIN` · `LAB_NEXT_ACTION_PATIENCE_MAX` · `LAB_NEXT_ACTION_MAX_TURNS` · `LAB_NEXT_ACTION_REPEAT_DAYS` | 1 · 4 · 12 · 7 | The customer's patience in unhelpful steps; the longest conversation; the window for a repeat contact |
| `LAB_NEXT_ACTION_TEST_SHARE` · `LAB_NEXT_ACTION_HOLDOUT` | 0.2 · 15 | The latest share of conversations held out for test, and the named walk-through holdout taken from it |
| `LAB_NEXT_ACTION_EMBEDDING_DIM` · `LAB_NEXT_ACTION_UMAP_NEIGHBORS` · `LAB_NEXT_ACTION_UMAP_MIN_DIST` · `LAB_NEXT_ACTION_UMAP_COMPONENTS` | 64 · 15 · 0.1 · 5 | The map: node embedding width, UMAP's neighbours and minimum distance (the many-dimensional one), and the dimensions HDBSCAN clusters on |
| `LAB_NEXT_ACTION_HDBSCAN_MIN_CLUSTER` · `LAB_NEXT_ACTION_HDBSCAN_MIN_SAMPLES` | 30 · 5 | HDBSCAN's minimum cluster size (chosen on data seed 7, decision 71) and minimum samples |
| `LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER` | 10 | The cluster tree's finer tier: the minimum cluster size the headline fit is condensed again at (decision 82, [10](10-maps-and-gnns.md)) |
| `LAB_NEXT_ACTION_MAP_MIN_DIST_2D` · `LAB_NEXT_ACTION_MAP_SPREAD_2D` · `LAB_NEXT_ACTION_MAP_SPREAD_RADIUS` | 0.5 · 1.5 · 6 | The 2-D picture only: its UMAP's minimum distance and spread, and the map units within which points fan out so none share a spot. The clusters come from the many-dimensional reduction and do not move (decision 83) |
| `LAB_NEXT_ACTION_HIDDEN` · `LAB_NEXT_ACTION_LAYERS` · `LAB_NEXT_ACTION_EPOCHS` · `LAB_NEXT_ACTION_LEARNING_RATE` · `LAB_NEXT_ACTION_TOP_K` | 64 · 2 · 50 · 0.005 · 3 | The recommender's GNN, its training, and how many actions it recommends |
| `LAB_NEXT_ACTION_DEPARTURE_PRICE` · `LAB_NEXT_ACTION_DROPOUT` · `LAB_NEXT_ACTION_HEAD_STEPS` | 0.05 · 0.3 · 4 | The price per nat of departing from the logged agent when the policy ranks actions (decision 67); dropout on the node vectors a decision point reads, in training; head-only passes after each graph step |
| `LAB_NEXT_ACTION_SCORECARD_FILE` | `lab/packs/next_action/scorecard.yaml` | The scorecard's weights, the owner's to set |

## Limits we build around

- Relate's `LOAD CSV` reads files of 8 MiB or less. The lab loads through the library instead.
- One commit cannot exceed Relate's cap: 64 MiB on 1.0.1 and 1.1.0, 256 MB by default on 1.6.0. A bigger one is
  refused whole with a `DataError`. Checked in wave 0 and on 1.6.0.
- Relate uses about 502 bytes per node and 404 bytes per relationship on disk, and a served store runs at 1.2 to
  1.5 times that in memory. From the docs.
- Relate's WebAssembly build has no Arrow or Parquet, so the in-browser timeline waits for 1.1.
- `relate push` fails on zoned datetime properties (1.0.1 and 1.1.0), so the push store carries timestamps as strings.
  1.6.0 pushes them; the push store keeps its strings (decision 89).
- Aura Free's limits differ between Neo4j's own pages: 200,000 nodes and 400,000 relationships in the docs,
  50,000 and 175,000 on the product page. The small seed fits the smaller one, and so do both examples together
  (measured on [98](98-measured.md)).
- Neo4j Community and Aura Free hold one database, so the two examples share it when both are loaded (decision 84).

## Measured

| What | Expectation | Status |
|---|---|---|
| Memory at 1M relationships | Relate about 0.6 to 0.8 GB running, PyG training about 0.5 GB, so an 8 GB laptop | Measured in wave 6: [98](98-measured.md) |
| `relate pull` at 100k and 1M relationships | No documented figure | Measured in wave 6, by Relate and by Bolt: [98](98-measured.md) |
| Image size with CPU PyTorch | Large | Measured in wave 6, and again with the map libraries on this branch: [98](98-measured.md) |
| The loop on Aura Free | No documented figure | Measured on 7 December 2026: [98](98-measured.md) |

## Where it lives

`compose.yaml`, `compose.next-action.yaml`, `Dockerfile`, `.env.example`, `lab/settings.py`.
