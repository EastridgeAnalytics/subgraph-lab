# 99 · Build status

The build runs by [97](97-development-plan.md), wave by wave. This page changes in the same commit as any piece
that lands. Each wave's report goes in `reviews/`.

| Wave | State | Report |
|---|---|---|
| 0 · pins, scaffold, contracts | Done, 12 November 2026 | [wave-0](reviews/wave-0.md), [Relate 1.0.1](reviews/wave-0-relate-1.0.1.md) |
| 1 · the data and the way in | Done, 13 November 2026 | [wave-1](reviews/wave-1.md) |
| 2 · find and score | Done, 13 November 2026 | [wave-2](reviews/wave-2.md) |
| 3 · communities, summaries, the rest of the app | Done, 13 November 2026 | [wave-3](reviews/wave-3.md) |
| 4 · the director's review | Done, 13 November 2026 | [mvp-review](reviews/mvp-review.md) |
| 5 · fix and redesign | Done, 13 November 2026 | [wave-5](reviews/wave-5.md) |
| 6 · measured numbers, packaging | Done, 15 November 2026 | [wave-6](reviews/wave-6.md) |
| Relate 1.1.0 · the pin moved | Done, 18 November 2026 | [relate-1.1.0](reviews/relate-1.1.0.md) |
| Relate 1.6.0 · the pin moved | Done, 8 December 2026 (decisions 89 and 90) | [relate-1.6.0](reviews/relate-1.6.0.md) |
| Next-best-action pack ([09](09-next-best-action.md)), on with `LAB_PACKS=fraud,next_action` | Built and integrated, 6 December 2026, on the `next-action` branch, not merged: the simulator, the guarded seed loader, `relate pull` (Bolt fallback), the map (11 clusters at seed 42 on the host), the recommender with its baselines and paired evaluation, stage, review, push and retract, and `next_action_run` running the whole run in the background. Walked end to end on a live Neo4j at the default size (run `run-20261206T161939Z-59474c`). The learned policy beats the logged agent on test but not the lookup table, and the graph's part is not measurable above the spread of training seeds. The map libraries are default dependencies (decision 74) | [next-action-wave-0](reviews/next-action-wave-0.md); the numbers on [09](09-next-best-action.md) |
| A general core, step one: the round trip carved | Done on the same branch, 6 December 2026, behaviour unchanged (the unit, live and pack suites as before, plus a test of the import direction). `lab/roundtrip/` holds only generic mechanics, with public names; the fraud example's halves of pull, stage, push, delta, queries, indexes and retract are in `lab/packs/fraud/roundtrip/`, its key rules in `lab/packs/fraud/keys.py`. One set of error bases in `lab/common/errors.py`, which the routes and tools map to a status; the ledger takes the run marker as an argument; `group_key` is the community and cluster key. The pack imports only the core (decision 75) | [next-action-carve-notes](reviews/next-action-carve-notes.md) |
| The fraud example becomes a pack | Done on the same branch, 6 December 2026, behaviour unchanged: the routes, OpenAPI document, MCP tools and instructions identical with the fraud example alone and with both examples on, and a scored fixture run's staged tables hash the same. Everything fraud-bound is in `lab/packs/fraud/` (its run, pipeline, generator, factors, contracts, slice, adapters, scoring, summaries, round trip and API); `LAB_PACKS` defaults to `fraud`, which holds the lab's own runs; the core imports no pack (decisions 76 to 79) | [next-action-fraud-move-notes](reviews/next-action-fraud-move-notes.md) |
| The write-back engine | Done on the same branch, 6 December 2026: `lab/writeback/` stages, reviews, pushes and retracts for any example from a spec, with 72 unit tests on real push stores and 3 live ones on their own Neo4j (decision 80). The next-action pack writes back through it; the fraud example keeps its own round trip | [next-action-writeback-notes](reviews/next-action-writeback-notes.md) |
| Maps and GNNs as core capabilities | Done on the same branch, 6 December 2026: `lab/mapping/` (the Node2Vec loop, UMAP, HDBSCAN, the three-tier cluster tree with a short name per node, the spread picture, `map_points`) and `lab/gnn/` (frames to `HeteroData`, the heterogeneous GraphSAGE encoder, saved weights), page [10](10-maps-and-gnns.md). The next-action pack uses all of them, the fraud example's first pass the Node2Vec loop (decisions 81 to 83, 85 and 86) | [next-action-map-notes](reviews/next-action-map-notes.md) |
| The merge, the join, the integration | Done on the same branch, 6 and 7 December 2026: the four tracks merged with one conflict; the pack on the write-back engine, writing back the map tree, the replay chain and the recommendations; the Next action screen served from the run's stores; one database for both examples, opt-in (decision 84); the judges' compose override; the docs and decisions. Measured on Aura Free on 7 December: A7, the fraud walk, and a next-action run and push ([98](98-measured.md)) | [merge](reviews/next-action-merge-notes.md), [join](reviews/next-action-join-notes.md), [integration](reviews/next-action-integration-notes.md) |
| LPFormer in the fraud example | Done, 9 December 2026, after the freeze and on the owner's word (decision 91): PyG's LPFormer as a fifth example under 100 lines and as the `lpformer` risk factor at 0.05, ticked by default, skipped with its reason over `LAB_LPFORMER_MAX_ACCOUNTS`; `to_pyg(features=True)`; one lock around numba's parallel code. Measured on the seed with it and without it: the alerts did not move, and its score did not pick out the planted accounts | The numbers on [98](98-measured.md) |
| TGN's size cap | Done, 9 December 2026, on the owner's word (decision 92): over `LAB_TGN_MAX_ACCOUNTS` accounts the TGN example trains nothing and says why, as LPFormer does, so a default run on a big slice skips both models and the README's first run unticks nothing. The evidence card's id list wraps at spaces | The numbers on [98](98-measured.md) |

## The MVP, by 11 December 2026

| # | Deliverable | Done means | Track | Status |
|---|---|---|---|---|
| 1 | Contracts | The run manifest, the staged-results table, the recipe file, the REST routes, the MCP tool list and the lint config, written and reviewed on day one | Integrator | Done in wave 0: `lab/contracts/`, `lab/common/`, `lab/runs.py` |
| 2 | Generator and seed | Accounts with devices, emails and addresses. Three planted patterns with ring ids, plus legitimate look-alikes. A small seed that fits Aura Free's smaller published limit, and 1M relationships for the measured page | Data | Done (1a): `lab/packs/fraud/generator/`, the `seed` and `seed-schema` services. `small` is 39,565 nodes and 150,000 relationships; `1m` is 276,987 nodes and 1,000,000 relationships, by the generator's own count; its pull is on [98](98-measured.md). `python -m lab.packs.fraud.generator.load` loads it into an empty Neo4j or Aura over Bolt, with a guard; a live test requires the same graph as the import (decision 52). Loaded into Aura Free on 7 December, twice, the second creating nothing (A7, [98](98-measured.md)) |
| 3 | Pull | `relate pull` from Aura into a fresh store per run. Parallel Bolt as the fallback. Both measured at 100k and 1M relationships | Data plane | Done (1b): `lab/packs/fraud/roundtrip/pull.py` on the generic `lab/roundtrip/pull.py`. Measured at the seed's size and at 1M relationships by both routes on [98](98-measured.md), and from Aura Free by Relate on the fraud walk's slice |
| 4 | Indexes and first pass | Node2Vec embeddings and account summaries, with vector and full-text indexes created in Relate | Adapters | Done: the indexes after every pull (1b); Node2Vec embeddings and template summaries on every account (2a). Measured at 1M on [98](98-measured.md); whole-store reads page through the account keys (wave 6) |
| 5 | Search-defined slice | Hybrid search plus hops, the size and memory shown before expansion, the cap enforced | Data plane | Done (2a): `lab/packs/fraud/slice/search.py`, `estimate.py`. A hop is an account step, `h` 1 by default (5c, decision 41). Run on the seed by the loop |
| 6 | Adapters | Table, PyG graph, PyG event stream in the TGB layout, NetworkX. Each with a test on the seed | Adapters | Done (1c): `lab/adapters/tabular.py` and `lab/packs/fraud/adapters/` |
| 7 | Examples | TGN scores, Node2Vec similar accounts, NetworkX communities and cycles, the statsforecast velocity factor. Each under 100 lines, each ending in stage and push | Adapters | Done: Node2Vec (2a), TGN (2c), velocity and NetworkX (3c), each under 100 lines and ending in stage and push. LPFormer joined them on 9 December (decision 91), and TGN took the same size cap that day (decision 92) |
| 8 | Risk scores and communities | The factor file with five rule factors, the policy that makes account scores, communities found per slice, the community score, ring recall against the planted rings | Scoring | Done: five rule factors, the policy, account scores and alerts (2b); communities and the community score (3a). Wave 5: both scores are noisy-ors (5a, decisions 39 and 45); communities form by shared identifier, then fast money, then payments (5b, decisions 42 and 44). Ring recall is reported (A11) on [wave-5](reviews/wave-5.md) |
| 9 | Summaries | The evidence schema and hash. Community and account summaries through the Anthropic API or the agent, the template otherwise. The number, member and wording checks. The cache | Scoring | Done (3b): `lab/packs/fraud/summaries/`. The API writer is tested against a mocked client; the template writes every summary until a key is set. The cache key leaves out the run id (5b) |
| 10 | Review and push | The dry-run plan plus the delta. `relate push` keyed, with a manifest and resume, creating `RiskCommunity` nodes and their links. Dispositions written back. The `LabRun` marker written last. Bolt as the fallback | Data plane | Done (1e): `lab/packs/fraud/roundtrip/stage.py`, `push.py`, `delta.py`, `retract.py` on the generic `lab/roundtrip/stage.py`, `push.py`, `delta.py`, `ledger.py`; a push never creates a customer node (decision 35). Tested live, and on the seed by the loop. The plan's created and updated counts come from the master graph (5c) |
| 11 | API and agent | FastAPI routes, the eight tools, Relate's skill and MCP wired for the agent | API | Done (2d): `lab/api/` and `lab/packs/fraud/api/`. Nine MCP tools (decision 38); a push needs a fresh review (decision 37). An agent's `apply_push` asks for the push and a person confirms it, in the app or with `python -m lab push RUN_ID --confirm`; `LAB_PERSON_CONFIRMS` off lets the tool push (decision 54). An agent ran the loop through both MCP servers. A recorded session with communities and summaries is [`demo/agent.md`](../demo/agent.md) (recorded 16 November, again on Relate 1.1.0 on 27 November, and on 2 December after decision 54, where the agent asks for the push and nothing is sent; decision 47). `demo/agent/run.py` records one from any shell (decision 51) |
| 12 | The app | The seven MVP screens, with accounts and communities on Results and the decision buttons. The 15-minute test, measured | App | Done: all seven screens (1d, 2e, 3d, 3e), brought up to wave 5's lab (5d). A run screen with no run chosen opens the newest run it can show or lists the recent runs, and Review and push only lists them (decision 55). A1 walked by a script from a clean clone, timed on [98](98-measured.md). A person's time is not measured |
| 13 | Compose, README, numbers, video | An `.env` for Aura and one command for the bundled Neo4j. AI use disclosed. A measured-numbers page. A video of one to two minutes | Docs | Done except the recording: compose and `.env.example`, the README's "Try it" and "How it was built" sections, [98](98-measured.md) with every number tied to its record, the shot list on [video](video.md). The image runs `relate` (Debian 13) and CI builds it. On 16 November the README was rewritten for the judges and `demo/` added: the walkthrough, the committed store, the folder READMEs (decision 46). On 7 December it was cut to about 650 words with three drawn pictures (decision 87). The recording is the owner's |

## Four weeks

| Week | In parallel | Working at the end of the week |
|---|---|---|
| 1, from 13 November | Contracts. Generator and seed. `relate pull` from Aura. The table and PyG adapters. The app with Connect and Slice | A slice pulled from Aura and visible in the app |
| 2 | Indexes and first pass. Search-defined slice. TGN and Node2Vec examples. The factor file and account scores. Review and push. MCP tools | Search a slice, score it, push to Aura after a dry run |
| 3, Thanksgiving week | Communities and the community score. The evidence schema and summaries. The velocity factor. Models, Results and Review screens. Timeline slider | The full loop, end to end |
| 4 | Measured numbers. README. Video. Fixes only after 7 December, and LPFormer on the owner's word (decision 91) | Freeze 9 December, submit by 11 December, 6:00 PM PST |

## How the work runs

Agents build the tracks in parallel, each in its own worktree and folder, against the contracts from row 1. One
person integrates, merges daily, and runs the whole loop on every merge.

- **Nothing merges without its test on the seed.**
- **Every track owns its folder.**
- **Only the integrator changes a contract, with a note in the repo.**
- The submission describes how the agents were used.

## Known, on the `next-action` branch

What this branch added, past the MVP: a general core (the generic round trip, the write-back engine, maps and GNNs),
the fraud example moved into `lab/packs/fraud/` unchanged, and the next-action example beside it with its screen and a
judges' compose override (the rows above). Known and not fixed:

- The Next action screen's step list counts every step on the run's manifest ("10 of 11", the push among them), where
  the run list counts only the steps the run's spec asks for ("7 of 7"). Both are true; the owner may want one count.
- After a retract the push step keeps the counts of the last push, while its status goes back to pending.
- The same seeds give another map and model inside the Linux image than on the Windows host
  ([09](09-next-best-action.md) says where they part; why is not measured).
- On this simulated data a lookup table matches the learned policy, and the graph's part is not measurable
  ([09](09-next-best-action.md)).
- Nobody has opened the map or the tree in Bloom.

Known with LPFormer (decision 91), and not fixed:

- A summary's clause on the factors that fired names the two that fired on the most members, ties by id, whatever
  their weight ([05](05-summaries.md)). So the LPFormer factor, like the TGN factor before it, can take a place from a
  heavier rule in that sentence. Ranking by weight is a rule for the owner to set.
- LPFormer's predicted counterparties show inside the evidence of an alert or a community. An account that did not
  alert shows the factor's id, score and weight and nothing more.
- LPFormer writes no relationships. Drawing its predicted links on the master graph needs a new kind of write, its
  retract and a rule for how many to draw.

## Out of scope for the MVP, on purpose

The Markdown review pack, the single-file run, the in-browser timeline, a local language model, Arrow Flight, any
model code of our own, retraining on dispositions, suppressions, whole-graph communities, 10M and 50M runs,
history and compare, the PyG remote backend, Aura Graph Analytics write-back, sign-in and roles. (The
`next-action` branch's core has model code of its own since decisions 81 and 86.)

## After the hackathon

The shape, not a commitment.

| Release | What's in it |
|---|---|
| 1.1, January 2027 | A review pack in Relate's Markdown codec: one note per alert, linked to its accounts, readable in Obsidian and diffable in git. Each run saved as one portable Relate file. The in-browser timeline on Relate's WebAssembly build. A local language-model profile for summaries. Whole-graph communities with GDS Leiden on Aura Graph Analytics, scored the same way. Arrow Flight on Aura Graph Analytics and AuraDS. The DGL adapter. History and compare. 10M relationships measured |
| 1.2, February to March 2027 | The full-population sweep: slices by key range or time window with a one-hop ring, a scheduler, resume. Retraining on reviewer decisions, and suppressions suggested by false positives. Re-scoring only the communities new events touch. Relate as a PyG remote backend. GNNExplainer and Captum adapters. Recipes on a schedule. Sign-in and roles |
| 2.0, second quarter 2027 | Model packs per use case (financial crime, churn, supply chain, identity), each a recipe, a factor file, an example and a review checklist. A run registry across instances. Audit export. GDS write-back parity. 50M relationships measured |

## What we claim, and what we still won't

Measured on [98](98-measured.md), each with its run: pull at the seed's size and at 1M by both routes, push, the
loop step by step, how big a search slice gets, Relate's running memory, the image, the scripted walk, the fraud walk
and A7 on one Aura Free instance, and the next-action walks on the host and in the image. Still not claimed:

- Anything from Aura beyond that one Free instance: no larger instance, no 1M pull from Aura.
- "Faster than" any other product. 98 compares Relate's pull only with the lab's own Bolt fallback.
- Model accuracy on real fraud or on a real help desk. Both examples' data is synthetic.
- That the next-action GNN beats a lookup table. On the simulated data it does not.
- How well communities match real rings, or how good the summaries are, outside the demo data.
- Summary cost per community.
- How long a person takes to get through the app.

## Hackathon rules we keep

From the final rules and the contest page, read 18 November 2026.

- Entries close on 11 December 2026 at 6:00 PM PST and can be edited until then. Judging runs 12 to 16 December.
- Started on or after 11 November 2026. Public on GitHub under MIT since 16 November, tagged with the topic `relate`
  (required) and `relate-neo4j-hackathon`.
- A persistent Relate store judges can inspect: `demo/store.rl`. Working code with Relate running.
- A README that says how Relate is used and why: the mode, why that mode, what the graph models, where the data
  lives.
- A video of one to two minutes, the entrant's own work, viewable without a login. The shot list is [video](video.md).
- The submission names the Relate capabilities, third-party tools and AI tools used, and says how AI was used.
- Scored on Relate and connected context (30 points), functionality and completeness (25), usefulness (20),
  documentation and reproducibility (15) and creativity (10).
- "Built with Relate by Neo4j" is fine; a logo or an implied endorsement is not. Nothing disparaging.
