# 08 · Decisions

Settled, then open. A later decision can replace an earlier one. The number stays.

## Settled

1. **The name is subgraph-lab and the licence is MIT.** The repo is `subgraph-lab`, renamed from `subgraph_engine`
   on 16 November 2026 (decision 46).
2. **The demo data is our own generator**, with planted mule rings, structuring and rapid pass-through, their
   ring ids recorded, and legitimate look-alikes beside them. Public fraud datasets with non-commercial licences
   stay out.
3. **Aura is the demo target.** A bundled Neo4j is the fallback for anyone without an account.
4. **`relate pull` and `relate push` are the paths in and out.** Parallel Bolt is behind both, and the route
   taken is recorded on the run.
5. **Slices can be search-defined.** Hybrid search picks the hits, hops pick up the rest, and the slice is what
   the models, the reviewer and the agent all see.
6. **Nothing reaches the master graph without a dry run and a confirm.** Push never deletes.
7. **Risk factors live in a YAML file** with a schema, and a policy file combines them. A new factor needs no
   code change.
8. **Communities are found per slice with NetworkX**, connected components first, then seeded Louvain (grouped by shared
   identifier first since decision 42). igraph and leidenalg are GPL and stay out.
9. **Summaries come only from a checked evidence object**, carry the innocent explanation, and fall back to a
   template on any failed check. The Anthropic API writes them when a key is set, else the agent, else the
   template.
10. **Reviewer decisions go back to Aura as `risk_disposition`.** Retraining on them is release 1.2.
11. **One lab container**, serving the store read-only through Relate beside it (decision 21), the bundled
    Neo4j optional.
12. **The app is React 18, Vite, TypeScript and Tailwind on FastAPI.** Seven screens in the MVP.
13. **The agent reads through Relate's MCP server and skill, and acts through the lab's tools** (nine since
    decision 38).
    The confirmed push is the lab's only writer to the master graph (the seed loader, decision 52, only fills an
    empty one): the app's route, `python -m lab push`, or `apply_push` with `LAB_PERSON_CONFIRMS` off. By default
    the agent's `apply_push` asks and a person confirms (decision 54).
    The seed loaders' rule is narrowed by decision 84.
14. **No model code of our own.** Adapters to PyTorch Geometric, the TGB layout, NetworkX and Arrow, and the
    libraries' own examples.
    Superseded by decisions 81 and 86: the core now holds a map, a GNN encoder and the Node2Vec loop.
15. **No number is published until it is measured.** Until then it is tagged "to measure", and the README says so.
16. **Freeze on 9 December 2026, submit by 11 December, 6:00 PM PST.** The final rules (13 November) close entries
    then; judging runs 12 to 16 December and winners are named on 17 December.
17. **Moved to 1.1:** the Markdown review pack, the single-file run, the in-browser timeline, a local language
    model, Arrow Flight, whole-graph communities.

Decisions 18 to 28 come from wave 0, which ran every Relate claim against 1.0.1
([review](reviews/wave-0-relate-1.0.1.md)).

18. **Python 3.12.** NetworkX 3.7 requires it. Replaces 3.11 on 07 and 97.
19. **PyTorch 2.12 on CPU, with pyg-lib 0.7.0 from PyG's wheel index.** Node2Vec needs pyg-lib. 2.12 is the
    newest PyTorch with pyg-lib wheels for both Windows and Linux.
20. **The bundled Neo4j is `neo4j:2026.08.1` community.** It serves the Query API v2 that pull and push use.
21. **No separate `relate` service.** No Relate server image is published. The lab image carries the checked
    `relate` binary and runs one `relate serve --read-only=live` for the current run's store, restarting it when a
    new run starts. Bolt, HTTP and MCP keep their ports.
22. **Push runs from a push store, never from the pulled store.** The push store holds only keys, `risk_*`
    properties, `Alert`, `RiskCommunity` and `LabRun` nodes and their links, with a uniqueness constraint per
    label. Pushing the pulled store would re-send every pulled property and merge parallel payments.
23. **Timestamps in the push store are UTC ISO-8601 strings.** `relate push` 1.0.1 fails with HTTP 400 on any
    zoned datetime property.
24. **Resume means pushing again what did not land.** `relate push` has no resume flag. The manifest records
    which entities landed; a resume pushes the rest. Keyed merge makes a resent batch harmless.
25. **Two URIs.** `NEO4J_URI` is for the Bolt driver; `NEO4J_QUERY_URI` is the `http(s)` Query API for Relate,
    derived from `NEO4J_URI` when unset. `--allow-plaintext` is added only for an `http://` URI.
26. **Host ports are settings** with the documented defaults, because a machine may already run Neo4j on them.
27. **The lab reads through `relate.connect()`.** Its cursor has `data()`, `to_arrow()`, `to_df()` and
    `graph()`. `relate.Database.execute_arrow()` exists too; the lab does not need it.
28. **`LabRun` is its own push**, after everything else in the run has landed.
29. **The search surface has fixed names.** Accounts carry `risk_embedding` (pushed) and `lab_summary` (not
    pushed); the indexes are `account_embedding`, `account_summary`, `community_embedding` and
    `community_summary`, created after every pull with `LAB_EMBEDDING_DIM` dimensions.
30. **The Connect screen can switch the master graph for this session.** `POST /api/connect/use` keeps the
    credentials in the lab's memory only, never on disk and never in a response; `.env` stays the default.
31. **A search slice reads a run store whose first pass is done.** The estimate names its run, or uses the newest
    such run; with none, it says to pull a schema slice first. A run whose recipe has a search slices its own
    store after its first pass.
32. **The lab creates uniqueness constraints on its own labels only** (`Alert`, `RiskCommunity`, `LabRun`) on the
    master graph before the first push, `IF NOT EXISTS`, and the review lists them. Never on a customer label.
    Since 8 December 2026 the check of which ones exist knows all three names Neo4j gives such a constraint
    (`UNIQUENESS`, `NODE_PROPERTY_UNIQUENESS`, `NODE_KEY`), in the fraud example's round trip as in the
    write-back engine.
33. **The vector query comes from the graph, not from the words.** Node2Vec embeddings describe structure, so a
    text query is not embedded: its full-text hits are found first and their mean embedding is the vector query.
    An account query uses that account's own embedding and summary.
34. **Examples are importable.** `examples/` is a package; the first pass calls the Node2Vec example's `embed`,
    and the scoring reads the TGN example's output, so each model runs in one place.
    Narrowed by decision 86: the Node2Vec loop lives in the core, and the example passes it on.
35. **A push never creates a customer node.** Before it sends anything, `apply` checks every account key in the push
    store against the master graph over Bolt and refuses the whole push when any is missing.
36. **The community score's weights live in the policy file** (`community.weights`, `community.min_size`), beside
    the account policy. Each part is in [0, 1] and the score is their weighted mean.
37. **A push, or an agent's request for one, needs a review newer than the last thing staged** (A2). Without one
    the route and the `apply_push` tool answer 409 and nothing is sent. `apply` itself still runs a dry run first.
38. **The agent's long tools queue their work and answer at once.** `egress` (the pull and the first pass) and
    `score` return the run id with status queued; a ninth tool, `run_status`, returns the manifest to poll. A
    blocking call longer than an agent's tool timeout left half-done runs behind (wave 2). `run_status` takes
    `wait_seconds` (up to 240) and answers early when the run stops running, so an agent waits without spinning.

Decisions 39 to 42 come from the wave 4 review ([mvp-review](reviews/mvp-review.md)).

39. **The account score is a noisy-or of weighted factors** (R1): `1 - Π(1 - wᵢ·sᵢ)`, over the rule factors for
    `risk_score_rules`, the model factors for `risk_score_model`, and all of them for `risk_score`. A factor that does
    not fire changes nothing and a new factor can only add. The policy file says `combine: noisy_or`; the weighted
    mean stays available. A weight is in [0, 1], how much that factor alone can say; a weight outside it is an
    error. The shipped file has three tiers: 0.65 for a rule enough alone, 0.20 supporting, 0.05 unproven.
40. **A recipe can choose its factors.** `factors` lists factor ids; unset means every factor in the file.
41. **Hops count accounts** (R2). One hop is one account-to-account step, by a payment or by a shared identifier;
    an identifier shared by more than `LAB_SHARED_MAX` accounts is no step. `LAB_SEARCH_HOPS` defaults to 1.
42. **Communities start from shared identifiers** (R6). Accounts joined by an identifier shared by at most
    `LAB_SHARED_MAX` accounts form the first communities; Louvain runs on the payment graph of the accounts left.
    Cycles count only when each payment comes after the one before it, and "money in and out within a day" has one
    definition (similar amounts) used by the factor, the summary phrase and the community's speed (R3).
43. **The Models screen shows real code.** `GET /api/models/{name}/source` returns a factor's Cypher or Python, or a
    model's example, read only, from paths inside the lab's own folders.

Decisions 44 and 45 come from measuring wave 5 on the seed ([wave-5](reviews/wave-5.md)).

44. **Fast money is a third way to form a community.** Between the identifier step and the payment step, two
    accounts the `in_and_out_within_a_day` factor fired on are linked by a payment the factor matched, and each
    component of at least `min_size` accounts is a community. The factor's evidence names the payments, so the
    pattern keeps one definition.
45. **The community score is a noisy-or of its parts**, like the account score: `community.combine: noisy_or`, each
    weight in [0, 1]. The shipped weights are 0.65 for the members' risk and 0.20 for each shape. The weighted
    mean stays available.
46. **The repo reads for the judge first.** Renamed to `subgraph-lab`. The root README opens on what a judge sees
    and links to `demo/`: the walkthrough of one planted ring as Markdown and as one HTML file, the run's store
    committed as `demo/store.rl` by `relate clone`, its recipe and manifest, and the scripts that remake the pages.
    Each code folder has a README. The "read the docs first" rule for builders moved to the README's last section
    and stays in `CLAUDE.md`.
47. **The agent's session is committed as its log, and its page is rendered from it.** `demo/agent/session.jsonl`
    is Claude Code's own output with only the two MCP servers allowed; `demo/build_agent.py` writes
    `demo/agent.md`. Nobody edits the page. The README states where the lab goes next and points at 99's 2.0 row.
48. **A plain-English page sits beside the README for readers who don't read code.** `about.html` is built by
    `demo/build_about.py` from `demo/about/about.md` and `demo/about/figures.js`, in Eastridge Analytics'
    technical-figures style. Its footer credits that skill with no link, because the skill's repo is private. This
    repo went public on 16 November 2026 and GitHub Pages serves the page from `main`, where the README links it.
    `.nojekyll` at the root makes Pages serve every file as written.
49. **The Relate pin follows Relate's release at submission.** The CLI, `relate-db` and the image's binary moved
    together to 1.1.0 on 18 November 2026, after the wave-0 rows and the tests ran on it
    ([review](reviews/relate-1.1.0.md)), and to 1.6.0 on 8 December 2026 (decision 89). `tools/install_relate.py`
    holds the version, and a test keeps the three in step. 98 names the version each number was measured on.
50. **The confirm is the JSON boolean `true` at every door.** The REST body, the `apply_push` tool and `run.push`
    refuse a string, a number or null. Before, `"yes"` and `1` were read as true. The MCP SDK checks a call against a
    model it builds from the tool's signature, so the signature carries each field's constraints: `StrictBool` on
    `confirm`, and the range of `wait_seconds`.
51. **One agent runner for every shell.** `demo/agent/run.py` replaces the shell script, which needed `sh`. It
    reads the two servers' ports from the lab's settings, the ones Compose publishes, so the agent's config follows
    the running lab. The prompt goes in on stdin and the config in a file, so nothing depends on the shell's quoting.
    It replaces the committed log only after a session that ends in a result with the two servers' tools and nothing
    else. `run.sh` stays as a wrapper.
52. **The demo seed has its own loader for an empty database, and it is not the lab.** `neo4j-admin import` cannot
    reach Aura, so `python -m generator.load` writes the generator's CSVs over Bolt: the same labels, types, property
    names and value types as the import, merging on each key, so a retried batch or a second run creates nothing. It
    reads first and goes on only when the database is empty or holds this seed and nothing else. A label or type
    outside the seed's, or a node whose key is not one of its keys, is refused before anything is written. A test
    loads the seed both ways into a throwaway Neo4j and requires the same graph. A7 runs it on Aura.
    The command is `python -m lab.packs.fraud.generator.load` since decision 78; decision 84
    narrows the rule for one database holding both examples.
53. **The run command builds, and a second clone names itself.** `compose.yaml` keeps its fixed project name and
    image tag, so every clone on a machine shares the bundled Neo4j, the runs and the image. The documented command
    is `up --build`, so the image always comes from the code in the folder. A second clone sets
    `COMPOSE_PROJECT_NAME` and its own ports in `.env`, which Compose reads before the file's name. Dropping the
    fixed name would not help: a clone made by the README is a folder called `subgraph-lab` either way.
54. **An agent asks; a person confirms.** `apply_push` refuses as before: without the JSON boolean `true` (decision
    50) and without a fresh review (decision 37). With both, it records `push_requested_at` on the run's manifest and
    sends nothing. A person confirms in Review and push, which says when the agent asked, or with
    `python -m lab push RUN_ID --confirm`, which prints the same review first. Both go through the REST route, which
    is unchanged. An agent that confirms its own write removes the one checkpoint before the system of record; the
    person reads the same dry run and delta the agent read. `LAB_PERSON_CONFIRMS=0` gives the tool its old
    behaviour, for CI and unattended runs.
55. **A run screen opens a run, and only a person picks the run to push.** Run, Results, Review and push and
    Timeline take the run from `?run=` in the address, then the run this browser last used, then the lab's list
    (`GET /api/runs`, newest first): Results and Timeline the newest finished run, Run the newest of any state, each
    with one notice that says the app picked it. Review and push never picks. It lists the newest ten runs and waits,
    because a push is on a run a person chose: the confirm (decision 54) is a person reading that run's review, and a
    run the app picked is one nobody chose. The run on screen becomes this browser's run and the address always names
    it, so the menu, a reload and a copied link keep it. A run the lab answers 404 for is named in a warning, with the
    same list, and this browser forgets it. Before, a fresh browser said "No run yet" while the lab held finished runs.
    The API is unchanged.

Decision 56 is held for other work. Decisions 57 to 86 were made on the `next-action` branch and are not merged.
57 to 64 are the next-best-action pack's wave 0 ([09](09-next-best-action.md),
[review](reviews/next-action-wave-0.md)); they were never published, so later work corrected them in place, and the
[integration notes](reviews/next-action-integration-notes.md) list each correction.

57. **A second use case is a pack, beside the fraud example.** It lives in `lab/packs/next_action/`: inside `lab`, so it
    ships in the lab's wheel and image with no packaging change and imports the lab's helpers directly, and under
    `packs/`, so the 2.0 row on [99](99-build-status.md) (model packs per use case) has its place. `LAB_PACKS` names the
    packs on. Unset, empty or blank, it means `fraud`, the fraud example alone (decision 76), and `.env.example` ships
    `LAB_PACKS=fraud`; `fraud,next_action` adds this pack; `next_action` alone turns the fraud example off. The core asks
    `lab.packs` for routes and tools in two places, `create_app` and `build_mcp`. With the fraud example alone, the nine
    tools, the routes, the screens and the image stay as they are. With this pack on, it adds eleven routes under
    `/api/next-action/` (six its tools share, five the Next action screen reads), six tools named `next_action_*`, and
    the screen. A pack run lives under `LAB_DATA_DIR/next_action/runs/`, so the lab's run list, worker and screens never
    see it, and has its own lock and its own push, because the lab's `apply_push` loads a lab run and pushes the
    payments shapes.
58. **The pack's libraries are an optional extra.** scikit-learn (for `sklearn.cluster.HDBSCAN`) and umap-learn are the
    `next_action` extra: `uv sync --extra next_action`. The lock gained six packages and moved none, and the image's
    `uv sync --frozen --no-dev` installs no extra. The pack imports them inside functions, its tests skip without them,
    and a tool that needs them answers 503 with the install command. Every licence is BSD, or Apache 2.0 with the LLVM
    exception: the licence check reads 109 distributions with nothing to look at. Superseded by decision 74.
59. **The pack's graph has its own labels and its own seed loader.** `Customer`, `Asset`, `Product`, `Firmware`,
    `Conversation`, `Turn`, `Action`, `Issue`, `Article`, the pack-written `MapCluster`, `ReplayStep` and `NextActionRun`,
    and the loader's `NextActionSeed`. None meets a payments name, and a test keeps it so.
    `python -m lab.packs.next_action load` fills an empty database, or one holding only these labels from the same seed
    (the fingerprint on `NextActionSeed`), and refuses anything else before it writes, as decision 52 does for the
    payments seed. Decision 84 narrows this for one database holding both examples.
60. **What the pack writes back, and what it never does.** Through the lab's write-back engine (decision 80), from one
    spec (`lab/packs/next_action/writeback/spec.py`), it sets `map_*` (`map_x`, `map_y`, `map_cluster`,
    `map_cluster_key`, `map_leaf_key`, `map_cluster_prob`, stamped `map_run_id` and `map_at`) and `next_action_*`
    (`next_action_logged_path`; where a replay exists `next_action_replay_path` and `next_action_replay_outcome`;
    `next_action_embedding` when the run asks; stamped `next_action_run_id` and `next_action_at`) on existing
    `Conversation` nodes. It creates its own `MapCluster` (one per kept tree node), `ReplayStep` and `NextActionRun`
    nodes, and `SPLITS_INTO` (parent to child), `HAS_MEMBER` (one per conversation, from the deepest kept node that
    holds it), `HAS_REPLAY_STEP` (to every step), `REPLAY_NEXT`, `REPLAY_CHOSE` and the keyed `RECOMMENDED`, each with
    the run id. `ConversationCluster`, `IN_CLUSTER` and `next_action_x`, `_y` and `_cluster*` are retired. Uniqueness
    constraints go on the master graph for its own three labels only. It never creates or deletes a customer's node.
    `relate push` merges every node it sends, even in a push of relationships only (measured in wave 0: a missing Turn
    was created bare), so the review counts every `Conversation`, `Turn` and `Action` key the master graph lacks, and one
    stops the push, as decision 35 does for accounts. Retract removes one run's writes by its id over Bolt. The push
    follows decisions 37, 50 and 54.
61. **`RECOMMENDED` has a key of its own.** `next_action_rec_key`, sha1 of the run, the turn and the action, with a relationship
    uniqueness constraint in the push store. `relate push` 1.1.0 takes a relationship's merge key from that constraint
    (or from `--rel-key`), so two runs' recommendations for the same turn and action sit side by side and each retracts
    by its run id. Without a key, relate keeps one relationship per type per pair, and a later run would overwrite an
    earlier one.
62. **The simulator is deterministic and replays with common random numbers.** Every draw is a hash of its parts
    (scenario seed, step, action, purpose), never a stream, so the same seed and size give byte-identical frames, and
    another policy run on the same scenarios meets the same customer reaction wherever it takes the same action. A
    replay is a paired comparison, conversation by conversation.
63. **The answer key stays out of the graph, and held-out conversations out of training.** True causes, planted
    patterns, best paths, patience and the oracle quality are Parquet only. The scorecard has two qualities: `quality`,
    from what a help desk can see, goes on the `Conversation`; `quality_oracle`, with right first action and path
    efficiency, does not. The map covers every conversation and forms its clusters without outcomes, quality or the
    survey. The model's training graph holds training conversations only; test and holdout are for evaluation and get
    the recommendations. *Narrowed, decided by the owner on 8 December 2026:* a replay is the simulator's output, not the answer
    key. The learned policy's replayed steps on test and holdout conversations go back (as `ReplayStep` chains and the
    replay path and outcome on the conversation), only for a run from simulated data. It cannot reach training: the
    pull names only the customer's labels and types, so neither `ReplayStep`, `MapCluster` nor any property the pack
    writes back comes into a run store's frames or a training graph (`tests/next_action/test_pull.py` and the live
    loop).
64. **Each step says what Relate did.** The pack's manifest has a `relate` entry per step and the lab's `routes` and
    `fallbacks`. The pull goes through `relate pull`; Bolt only when the Query API cannot be reached, with the lab's own
    rule and its own writer keyed by the pack's labels. A run built from a generator folder records its route as
    `frames`, never as `relate`.

Decisions 65 to 73 are the pack's three build tracks and their integration, on a branch, not merged.

65. **The map leaves the closing turn out.** A conversation's last turn (confirming, handing off, or the turn the
    customer gave up on) is its outcome in the agent's own words. It is dropped from the conversation's vector and from
    the walks Node2Vec takes, so a cluster's defeat rate is something the map found, not something it was told.
66. **The map reads the device from the conversation's own asset.** The conversation's `ABOUT_ASSET` gives its product
    family and firmware whether or not the agent looked the device up. Gating the device on a look-up scored worse on the
    map report, and the map describes the logs; it chooses nothing. The recommender is the other way round: its view has
    the device only after a look-up, as an agent would.
67. **The recommender has two heads and prices a departure from the logs.** A value head estimates the conversation's
    return for each allowed action; a behaviour head estimates what the logged agent does. The policy ranks by value plus
    `LAB_NEXT_ACTION_DEPARTURE_PRICE` (0.05) times the log of the behaviour probability, so an action the logs almost never took
    there needs a clearly better estimate to win. It is a ranking, not a probability. The price, the dropout and the head
    steps are settings on [07](07-what-runs-where.md), the owner's to set.
68. **The return is the conversation's quality, undiscounted.** Every decision in a conversation is credited with its
    `quality` / 100, which a help desk can see and which already charges for length. No discount per turn: on the design
    seed a discount of 0.95 taught the model to skip the two questions a setup question needs. The answer key's
    `quality_oracle` never reaches training.
69. **The logged queue has two kinds of agent the view cannot tell apart.** `LAB_NEXT_ACTION_THOROUGH_SHARE` (0.30) of
    conversations go to a thorough agent who looks the device up early and avoids the planted mistakes; the rest go to
    the standard rules with them. So the logs hold the right action working in each pattern's context. Each turn's
    propensity is the exact probability of its action given the view, over the hidden kinds and the exploration.
70. **The holdout is chosen to show every pattern.** From the test period: the two latest conversations of each planted
    pattern and the decoy, then the latest others, up to `LAB_NEXT_ACTION_HOLDOUT` (15). It is a walk-through, not a statistic;
    the test split carries the numbers.
71. **The map's minimum cluster size is 30.** At 10 the real simulator gave 33 clusters, many for a person to read. On
    data seed 7 the map report tried 10, 15, 20 and 30 and every one kept P1, P2 and P4 each at 60% or more in one
    cluster, P1's and P2's cluster defeat above the overall rate, and noise at or under 10%; 30 is the largest, so it is
    the default. On seed 42 it gives 11 clusters and no noise on the Windows host (inside the Linux image the same
    seeds leave conversations as noise: [09](09-next-best-action.md)). The cost: P1's cluster grows from 60 conversations at 72%
    defeat (size 10) to 78 at 55%, so the firmware blind spot reads less sharply. The numbers are on
    [09](09-next-best-action.md).
72. **A run from frames records its route on `relate`, not on `routes`.** The lab's `Route` is Relate or Bolt, and the
    payments contracts stay as they are. A run built from a generator folder has no `routes["pull"]`; its
    `relate["pull"]` says that no Relate pull and no Neo4j were involved, and its step note says `route frames`.
73. **`next_action_run` runs the whole run on one background thread.** It makes the run, marks it running and answers at once
    with the id; the thread holds the run's claim and does pull, frames, map, train, evaluate, recommend and review in
    that order, each on the manifest. One pack run at a time per lab process: a second is refused with 409, never
    queued. A run whose spec names no generator folder has no answer key, so its `evaluate` step is skipped with the
    reason. The push is never part of it.
74. **The map libraries are default dependencies.** scikit-learn (for HDBSCAN) and umap-learn are in `dependencies`,
    not an extra: the map is a capability of the lab, not of one pack. scikit-learn is pinned to 1.9 because the cluster
    tree will read its internals. Six packages joined the lock (joblib, llvmlite, numba, pynndescent, scikit-learn,
    umap-learn) and none changed version. Measured on 7 December ([98](98-measured.md)): the image is 1.18 GB
    compressed and 5.34 GB unpacked, against 1.01 and 4.66 on 16 November, and built in 860 s with no cache.

Decisions 75 to 86 make the lab a general core with two worked examples on it, in the order they were made: the
round trip carved ([notes](reviews/next-action-carve-notes.md)), the fraud example moved into a pack
([notes](reviews/next-action-fraud-move-notes.md)), the write-back engine ([notes](reviews/next-action-writeback-notes.md)),
maps and GNNs ([notes](reviews/next-action-map-notes.md)), the join ([notes](reviews/next-action-join-notes.md)) and the
integration ([notes](reviews/next-action-integration-notes.md)). The merge made none.

75. **The round trip's core is generic and public.** `lab/roundtrip/` holds the mechanics any pack needs, with public
    names: the fresh store and `relate pull`, the Bolt fallback's readers and its one writer, the loader, the checks on
    a staged table, the dry run, the ledger, the push and its Bolt writes, and the reads behind a delta. It names no
    pack's labels and imports no pack. The fraud example's shapes (its pull statements and search indexes, its three
    staged kinds, its review, delta, push with `LabRun` last, and its retract) live in `lab/packs/fraud/roundtrip/`, and
    its key rules in `lab/packs/fraud/keys.py`. Errors carry their meaning on a small set of bases in
    `lab/common/errors.py` (`NotConfirmed`, `RunNotReady`, `NothingStaged`, `InvalidStaged`, `UpstreamFailed`), and
    `as_api_error` maps each to a status, so the API layer imports no pack. The ledger takes the run marker's label as
    an argument, so one ledger serves `LabRun` and `NextActionRun`. `lab.common.ids.group_key` is the one formula for a
    community's key.
76. **The fraud example is a pack, on by default.** It lives in `lab/packs/fraud/`, and `LAB_PACKS` defaults to `fraud`.
    The first pack whose package says `LAB_RUNS = True` (the fraud example) is the default pack: its runs are the lab's
    own (`lab.Run`, `/api/runs`, the worker, `python -m lab run` and `push`), its routes go where the lab has always
    listed them, around the core's run routes, and its MCP tools and instructions come first. With `LAB_PACKS` unset
    and with `fraud,next_action`, the fraud example's routes, OpenAPI document, tools and instructions are the same as on
    `main`.
77. **The core names no use case.** Nothing under `lab/` but `lab/packs/<name>/` imports a pack by name; the registry in
    `lab/packs/__init__.py` is the one module that loads one, with `importlib`, and the only one that imports
    dynamically. `tests/core/test_import_direction.py` holds the line, over every core folder, `lab/writeback/`,
    `lab/mapping/` and `lab/gnn/` among them.
78. **The demo bank's commands are `python -m lab.packs.fraud.generator` and `python -m lab.packs.fraud.generator.load`**,
    with no top-level stub. The generator lives in `lab/packs/fraud/generator/`.
79. **The factor files live in `lab/packs/fraud/factors/`.** `LAB_FACTORS_FILE` and `LAB_POLICY_FILE` keep their names
    and, unset, mean the shipped files there, from any working folder.
80. **One write-back engine in the core, driven by a spec.** `lab/writeback/` stages, reviews, pushes and retracts for
    any example from a `WritebackSpec` it builds: property targets (`<prefix>*` on existing customer nodes, stamped
    `<prefix>run_id` and `<prefix>at`), own nodes (stamped `run_id` and `created_at`, deleted by run id), relationships
    between keyed nodes (a key and a prefix when both ends are the customer's), and a run marker pushed last. The push
    store's constraints, the `--labels`, the master graph's constraints (own labels and the marker only), the customer
    keys checked before a push, the plan's counts, the Bolt fallback and the retract all come from the spec. A staged
    table is its kind's whole set. A key another run holds on the master graph stops a push, as a missing customer key
    does. The engine keeps decisions 32, 35, 37, 50, 54, 60 and 61 for every example, and names no example's labels. The
    next-action pack writes back through it; the fraud example keeps its own `lab/packs/fraud/roundtrip/`.
81. **Maps and GNNs are capabilities of the lab, not of one example.** `lab/mapping/` holds Node2Vec over any
    heterogeneous graph, the UMAP reductions, one HDBSCAN fit, the cluster tree, the 2-D layout and one entry point,
    `map_points`; `lab/gnn/` holds frames to `HeteroData`, a heterogeneous GraphSAGE encoder and saved weights with a
    content hash. Both take their numbers as arguments, read no setting and name no example; a test scans them for an
    import of a pack or an example and for an example's words. An example builds the vectors or the head and describes
    what comes back. The next-best-action pack's model composes the core encoder with its head; the encoder is built
    first, so the same seed trains the same weights (measured on seed 42: every tensor equal), and the hash, which reads
    tensor names, moved from `cb3067c5a8b480c6` to `7b4d49db7fb105c5`. This supersedes decision 14: the lab has model
    code of its own, built from PyTorch Geometric's and scikit-learn's parts.
82. **The cluster tree keeps three tiers from one fit.** The headline clusters' HDBSCAN fit is condensed again at a finer
    minimum (`LAB_NEXT_ACTION_HDBSCAN_FINE_MIN_CLUSTER`, 10, for the next-action pack) with scikit-learn's
    `_condense_tree`. Kept: the root, the headline clusters (each an exact node of the finer tree), and the finer tree's
    leaves under their nearest headline ancestor or the root. Each member attaches once, to the deepest kept node that
    holds it. A node's key is sha1(run id | lowest member key | size), because the run id and lowest member alone give
    a parent and its child one key. On seed 42 on the Windows host: 1 root, 11 headline and 33 finer nodes (the finer
    tree itself: 69 nodes, depth 13, 35 leaves). The internals are guarded by a test and, missing at run time, replaced
    by two public fits, logged.
83. **The picture spreads; the clusters do not move.** The 2-D UMAP has its own minimum distance and spread
    (`LAB_NEXT_ACTION_MAP_MIN_DIST_2D`, `LAB_NEXT_ACTION_MAP_SPREAD_2D`), then points still closer than
    `LAB_NEXT_ACTION_MAP_SPREAD_RADIUS` map units fan out on a golden-angle spiral, in key order, so no two conversations
    share a spot. Defaults 0.5, 1.5 and 6, chosen on data seed 42 on the Windows host: of the twelve settings measured
    ([10](10-maps-and-gnns.md)), the only one that leaves no two conversations within 5 units and keeps the 2-D
    neighbours' cluster agreement at or above 99% (99.09%). The cost: pattern agreement from 96.19% to 95.74%.
84. **Decisions 52 and 59, narrowed: one database for both examples, opt-in.** *Decided by the owner, 8 December 2026.* Each
    seed loader fills an empty database or finishes its own load, and refuses anything else, by default. An explicit
    option on each (`python -m lab.packs.fraud.generator.load --alongside next_action` or `LAB_SEED_ALONGSIDE=next_action`;
    `python -m lab.packs.next_action load --alongside fraud` or `LAB_NEXT_ACTION_SEED_ALONGSIDE=fraud`) also accepts the
    other example's exact labels and relationship types, its write-backs included; the next-action example's data is
    accepted only with its `NextActionSeed` marker. Neo4j Community and Aura Free hold one database, so this is how the
    judges' compose override (`compose.next-action.yaml`) and the video put both examples in one. The lab still writes
    to the master graph only through a confirmed push.
85. **Every kept tree node has a short name.** The core names each node of the cluster tree (`lab.mapping.tree.node_names`)
    and `map_tree.parquet` carries it as `name`: the root `All`; a headline cluster `Cluster N`, N its label; a finer
    cluster under headline N `Cluster N.k`; a finer cluster directly under the root, whose members are all headline
    noise, `Noise cluster k`. k counts from 1 among siblings, the largest first, then by lowest row (until 8 December
    by key, which carries the run id, so two siblings of one size could swap names between runs). The next-action pack
    writes it back as `MapCluster.name`, so Bloom has something short to caption a node with, and the Next action
    screen shows it where it showed a 40-character key.
86. **The core imports no model example; the Node2Vec loop lives in the core.** `lab.mapping.embed.embed` is the lab's
    one Node2Vec training loop. `examples/node2vec` imports it from there and runs it on a slice, and the fraud example's
    first pass still calls it through that example (decision 34). The import-direction test refuses `examples` from any
    core module, so an example may sit on the core and never the reverse. Seed-42 training on the Windows host is
    bit-identical before and after the move.
87. **The README is short and drawn.** Decision 46's README, reshaped on 7 December 2026: about 650 words and one
    table, in nine short sections that open on one sentence, a picture of the round trip and four commands. Its three
    pictures are SVG files in `architecture-docs/diagrams/`, each with a dark twin for GitHub's dark theme, all six
    written by `draw.py` there. What left
    the README went to the pages that already covered it: what the lab needs to 07, the agent's setup to 06, the
    step, code and page table to the index of these pages, and working on the code to `tests/README.md`. The
    contest's four points on Relate stay under "How it uses Relate", the AI-use disclosure under "How it was built",
    and the "read the docs first" rule in the last section. The test counts left the README because no record on 98
    holds them.
88. **The docs lead with the loop.** The lab enriches a Neo4j graph from a subgraph, and since 8 December 2026 the
    architecture pages say so first. The index groups the pages into the loop, which is the same for any graph (00, 01,
    10, 06 and 07), and the two worked examples on it (fraud on 02 to 05, next best action on 09). Page 00 states the
    loop in six steps and what a run adds to the master graph: properties on nodes already there, nodes and
    relationships of the example's own, and a run marker. No page was renamed or renumbered, and no behaviour changed.
89. **The Relate pin moved to 1.6.0 on 8 December 2026**, under decision 49: Relate 1.6.0 came out that day. The CLI,
    `relate-db` and the image's binary moved together ([review](reviews/relate-1.6.0.md)). Three things had to change.
    The loader knows Relate's refusal of a big commit by its wording, because the cap is 256 MB by default from 1.3.0
    and the text no longer says 64. The Bolt fallback knows 1.6.0's words for a Query API it cannot reach ("reached
    no Query API origin", "Query API request to ... failed"). And `relate push` carries zoned datetimes from 1.5.0,
    so the live tests make a batch fail with a UUID, which the test Neo4j cannot store. Decision 23 stands: the push
    store carries UTC strings. The demo quoted `relate serve`'s hint line in 1.6.0's words until 9 December 2026.
    Relate prints that line only when an agent runs the command, so the page now shows the two lines a person sees.
    Opening `demo/store.rl` for writing on 1.6.0 migrates it, so the page's commands stay read-only. The library now
    releases Python's GIL while a store closes, which opened a race in the worker; decision 90 closes it.
90. **A claim waits while the worker closes a finished run.** A request that arrives while the worker is closing a
    run whose steps are over waits for the close, up to 30 seconds (`CLOSE_WAIT` in `lab/api/worker.py`), instead
    of being refused with `RunBusy`. From Relate 1.5.0 the Python package lets other threads run during `close()`,
    so an agent that called `preview_push` as soon as `run_status` said the score was done was refused. On 1.1.0
    the package held the GIL, so the request waited for the close without the lab knowing. A run that is mid-step
    is still refused at once.
91. **LPFormer joins the fraud example on 9 December 2026, after the freeze.** The owner asked for it on 8 December:
    the lab is for running open-source graph models on a Neo4j subgraph, and its PyTorch Geometric models were
    Node2Vec, TGN and GraphSAGE. LPFormer is PyG's link-prediction transformer, first posted in October 2023, and the
    example is PyG's own with the slice for its data ([03](03-models-and-adapters.md)). It is a feature past the freeze on
    [99](99-build-status.md), not a fix. What was decided with it: **It is a contract change.** `ModelName` gains
    `lpformer`, so the `Recipe`, `RunRequest`, `SliceRequest` and `EgressIn` schemas change, and the recipe's default
    list of models has it after `tgn`. **It is ticked by default and capped.** Over `LAB_LPFORMER_MAX_ACCOUNTS`
    accounts (2,000) the example builds nothing and writes one sentence, which the models step's note and the factor's
    skip reason both carry, because its time grows faster than the slice ([98](98-measured.md)). TGN stays uncapped
    (until decision 92, the same day); the check is one call (`lab/packs/fraud/model_cap.py`) another model can
    make. **It writes a score and its
    evidence, not relationships.** The `lpformer` factor is a model factor at 0.05, the unproven tier, so it can raise
    a score and cannot raise an alert alone. Its evidence names up to five accounts the model predicts a link to.
    Drawing those links on the master graph needs a new kind of write, its retract and a rule for how many to draw,
    and waits. **The PyG adapter can give features.** `to_pyg(features=True)` adds nine structural numbers per node,
    which LPFormer needs; the default stays none. **One lock goes around numba's parallel code**
    (`lab/common/numba_lock.py`). LPFormer's PageRank and the map's UMAP both run in numba's thread pool. On Linux
    that pool is the `workqueue` layer, which aborts the process when two threads enter it at once, and the server
    runs a fraud run and a next-action run in separate threads. The lock lets one in at a time, around those two
    calls only. TBB would also do it, as a new native dependency. **The pages make no accuracy claim for it.** On the
    seed its score did not pick out the planted accounts, and [98](98-measured.md) says so.
92. **TGN takes the same size cap as LPFormer, on 9 December 2026.** The owner decided it the day LPFormer merged. A
    default run on the whole seed trained TGN on every account's payments. The model step took 16 minutes in one run
    and was still going at 27 in another, so the README told a first-time user to untick it. Over
    `LAB_TGN_MAX_ACCOUNTS` accounts (2,000) the example now trains nothing and writes one sentence, which the models
    step's note and the `tgn` factor's skip reason both carry, as decision 91 set for LPFormer. Both models stay
    ticked by default. **It changes what a default run does.** On a slice over the cap the `tgn` factor is skipped
    where it used to score, so such a run's scores have no TGN part. The factor is at 0.05, the unproven tier, and
    could not raise an alert alone. To train TGN on a bigger slice, raise the setting
    ([07](07-what-runs-where.md)). **The cap is LPFormer's number, not one fitted to TGN.** At 2,047 accounts a call
    took 37 seconds, less than half of LPFormer's time there ([98](98-measured.md)); one number for both keeps the
    rule simple to say. The scripted walk for A1 no longer unticks anything, and `--untick-tgn` walks it the old
    way. The fraud walkthrough's runs were made with TGN unticked, before the cap, and its page says so.

## Open

| Question | What depends on it | Who |
|---|---|---|
| TGB's licence (no licence field on PyPI) | Whether the name goes in the README. The layout works either way | The integrator |
| `relate pull` speed at 100k and 1M from Aura | Whether Bolt stays a fallback or becomes the default | Data plane, week one |
| Aura Free's real limit | The seed size | When the seed loads |
| Whether pushed vectors land the way Neo4j's vector index wants | "Similar accounts" on Aura after the push | Data plane |
| Cost per summary | The default of 20 communities and 50 alerts | Scoring, measured |
| The first factor list, its weights, and the wording rules for summaries | What ships in `factors.yaml` | The project owner |
| The next-best-action scorecard's weights and the simulator's shares | What "quality" and "defeat" mean on 09 | The project owner |
| Whether the 2-D map keeps HDBSCAN's clusters apart in Bloom | The map's picture, and whether to cluster on the 2-D map instead. On the spread coordinates, 99.1% of a conversation's ten nearest neighbours share its cluster at seed 42 on the host (99.2% before the spread) and no two sit within 5 units; nobody has looked in Bloom | A person in Bloom |
| `next_action_embedding` or `map_embedding` | The name each conversation's map vector goes back under, when a run asks for it. Kept as `next_action_embedding` (decision 60) | The project owner |
| Why the same seeds give another map and model in the Linux image than on the Windows host | Whether a judge's numbers can match page 09's. Where they part is on [09](09-next-best-action.md) | To measure |
