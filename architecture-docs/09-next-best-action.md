# 09 · Next best action

The lab's second worked example, beside the fraud example, on the same core ([10](10-maps-and-gnns.md) for its maps
and GNN, [01](01-the-round-trip.md) for its write-back) and on with `LAB_PACKS=fraud,next_action` or the judges' compose
override. A help agent on the website of a made-up
maker of connected home and small-office devices talks with customers. At every turn it picks a next action. The lab
loads those conversations into Neo4j as a graph, pulls them into Relate, draws a map where failing conversations
cluster, learns a better next action from the logs, and writes both back under a run id after a person confirms.

The pack is built on a branch, not merged: the simulator, the seed loader, the pull, the map, the recommender,
the review, the push and the retract, and one run from `next_action_run` to the review. It was walked end to end on a live Neo4j
(run `run-20261206T161939Z-59474c`, 6 December 2026, data seed 42). Every number on this page names the run or the command that made it; anything else is to measure.

```mermaid
flowchart LR
  sim["Simulator<br/>scenarios · the logged agent · answer key"]
  pq[("Parquet frames<br/>conversations · turns · scorecard")]
  master[("Neo4j<br/>Customer · Asset · Conversation · Turn · Action")]
  store[("Run store<br/>relate pull")]
  map["Map<br/>vectors · UMAP · HDBSCAN"]
  learn["Recommender<br/>GNN on the training graph"]
  replay["Replay<br/>held-out scenarios, paired"]
  pstore[("Push store<br/>map_* · next_action_* · MapCluster · ReplayStep · RECOMMENDED")]
  person["A person confirms"]
  sim --> pq -->|"seed loader, guarded"| master
  master -->|relate pull| store
  store --> map --> pstore
  store --> learn --> pstore
  learn --> replay --> pstore
  sim -.->|"answer key, never in the graph"| replay
  pstore -->|"relate push --dry-run"| person
  person -->|relate push| master
```

## What holds

- **Off unless `LAB_PACKS` names it: `LAB_PACKS=fraud,next_action`.** `LAB_PACKS` defaults to `fraud`, the fraud example
  alone, with its nine tools, its routes, its screens and its image as before (decision 57). On, eleven routes under
  `/api/next-action/` (six the tools share, five the app's Next action screen reads), six tools named
  `next_action_*` and the Next action screen appear.
- **Relate is the way in and the way out.** The run pulls with `relate pull`, reads from the run store, stages in a push
  store, shows `relate push --dry-run`, and pushes with `relate push`. A step that cannot go through Relate says so on
  the run's manifest.
- **A push never creates or deletes a customer's node.** It goes through the lab's write-back engine (`lab/writeback`):
  it sets `map_*` and `next_action_*` properties on `Conversation` nodes, creates `MapCluster`, `ReplayStep` and
  `NextActionRun` nodes and `SPLITS_INTO`, `HAS_MEMBER`, `HAS_REPLAY_STEP`, `REPLAY_NEXT`, `REPLAY_CHOSE` and
  `RECOMMENDED` relationships, all carrying the run id. Retract removes one run's writes by its id (decision 60).
- **A person confirms the push.** An agent's `next_action_apply_push` asks; `LAB_PERSON_CONFIRMS` works as for the lab.
- **The answer key never enters the graph.** True causes, planted patterns, best paths, patience and oracle quality stay
  in Parquet. A replay is the simulator's output for test and holdout conversations, written back only for a run from
  simulated data; it never reaches training (decision 63, narrowed; proposed, waiting for the owner).
- **Held-out conversations never reach training.** The training graph is built from training conversations only.
- **The data is invented.** No company, brand, client or person is named in it.

## The graph

The customer's own nodes, as the seed loader writes them and `relate pull` brings them back:

| Label | Key | Properties |
|---|---|---|
| `Customer` | `customer_id` | `segment` (home or small office), `since` |
| `Product` | `product_id` | `family` (router, camera, doorbell, hub, thermostat, plug), `model_code` |
| `Firmware` | `firmware_id` | `product_id`, `version`, `released_at` |
| `Asset` | `asset_id` | `serial`, `registered_at` |
| `Issue` | `issue_id` | `name` |
| `Action` | `action_id` | `name`, `kind`, `needs_lookup`, `ends_conversation` |
| `Article` | `article_id` | `topic`, `family` (none for a general article), `title` |
| `Conversation` | `conversation_id` | `started_at`, `ended_at`, `outcome`, `handoff_required`, `defeat`, `turns`, `clarifying_questions`, `repeated_actions`, `quality`, `csat`, `repeat_contact_7d`, `split` |
| `Turn` | `turn_id` | `index`, `reaction`, `at`, `propensity`, `explored` |

| Relationship | From | To |
|---|---|---|
| `OWNS` | Customer | Asset |
| `IS_MODEL`, `RUNS_FIRMWARE` | Asset | Product, Firmware |
| `FIRMWARE_OF` | Firmware | Product |
| `STARTED` | Customer | Conversation |
| `ABOUT_ASSET` | Conversation | Asset |
| `REPORTED`, `DETECTED_AS` | Conversation | Issue: what the customer said, and what the agent read |
| `HAS_TURN` | Conversation | Turn |
| `NEXT` | Turn | Turn |
| `TOOK`, `OFFERED` | Turn | Action, Article |

Timestamps are UTC ISO-8601 strings. Every key has a uniqueness constraint. A single `NextActionSeed` node holds the seed's
fingerprint for the loader's guard. None of these names is a payments name (`Account`, `Device`, `Email`, `Address`,
`TX`, `Alert`, `RiskCommunity`, `LabRun`); a test keeps it so.

## The simulator

The simulator is the answer key. It knows every conversation's hidden truth and its shortest resolving path, so a
policy's choices can be scored exactly. It is deterministic for a seed: the same seed and size give the same bytes.

### The world

About 400 customers, each with one to three registered devices: a product, a firmware version, a serial. Six product
families, three or four firmware versions each. Forty help articles: one per topic (restart, network, pairing, setup)
for each product and in general, plus general articles on warranty, returns and the like. What a customer comes in
about depends on the family: a picture or audio freeze happens only on cameras and doorbells.

### Issues, causes and best paths

The customer states one of eight issues. Behind it is a true cause the agent cannot see. The agent reads a detected
issue, usually the stated one.

| Stated issue | True causes | The fix | Best path |
|---|---|---|---|
| Restarts on its own | firmware bug, on the camera at firmware 2.1.0 only (60% of that device's conversations are about restarts); else power supply (60%) or overheating (40%) | firmware update · power check · restart article | look up, update, confirm · power check, confirm · article, confirm |
| Drops off the network | weak signal (70%), stale configuration (30%) | network article · factory reset | fix, confirm |
| Will not power on | power supply (75%), faulty unit (25%) | power check · replacement | fix, confirm · look up, replacement |
| The app cannot find the device | pairing mode (60%), band mismatch (40%) | pairing article · network article | fix, confirm |
| Picture or audio freezes | streaming settings (70%), overheating (30%) | setup article · restart article | fix, confirm |
| A setup question | how to | setup article, after two clarifying questions | ask, ask, article, confirm |
| Arrived damaged | damaged in transit | replacement | look up, replacement |
| A part is missing | missing part | replacement | look up, replacement |

A replacement needs a person to approve it, so starting one is a hand-off that policy requires. Besides P2's misread,
`LAB_NEXT_ACTION_GENERAL_MISREAD` (3%) of the other conversations are read as some other issue (never a freeze).

### The actions

Twelve, each with preconditions, so no policy can pick nonsense: the action mask.

| Action | Masked when |
|---|---|
| Ask a clarifying question | three already asked |
| Look up the device | already looked up |
| Offer the restart, network, pairing or setup article | never; offering one twice is a repeat |
| Walk through a factory reset; guide a power-supply check | never |
| Advise a firmware update; start a replacement | the device is not looked up yet |
| Hand off to a person | never |
| Confirm resolved | the customer has not said it works |

Once the customer says it works, only confirming or handing off is allowed. `sim.simulator.state_from_history` is the one
place outside the simulation that rebuilds the state, and so the mask, from what a view shows; the model's decision
points and the logged agent's propensities both use it, and a test checks it against `simulate` at every step.

### The customer

Each customer has a patience budget, one to four unhelpful steps, the small numbers likelier. Each action helps, is
neutral, or is unhelpful: the fix for the true cause helps once its preconditions hold; looking up and the first
clarifying question are neutral (the first two for a setup question); a wrong action or a repeat is unhelpful, and costs
two steps for a customer who already knows they need a replacement. When unhelpful steps exceed patience the customer
asks for a person (60%) or leaves. Every draw is a hash of (scenario seed, step, action, purpose), so the same action at
the same step gets the same reaction under any policy.

`LAB_NEXT_ACTION_RETURNING_SHARE` (18%) of the calendar's slots are for a returning customer: one whose conversation in the
last seven days did not resolve (a resolved one only rarely) comes back about the same device and the same hidden
cause, a little less patient.

### The logged agent and its planted patterns

The current strategy being studied is two kinds of agent working one queue, and the view cannot tell which one a
conversation got (decision 69). `LAB_NEXT_ACTION_THOROUGH_SHARE` (30%) go to a thorough agent: it looks the device up early,
advises a firmware update only when the firmware is not the family's newest, tries the setup article first on a camera
or doorbell read as a network drop, skips the three questions, and starts with the power check. The rest go to the
standard agent, a rule per detected issue with the planted weaknesses below. Both explore: 12% of the time a random
allowed action. Each turn's propensity is the exact probability of its action given the view, over the hidden kinds
and the exploration.

| Pattern | What the standard rules do | Why it is wrong, or right |
|---|---|---|
| P1 firmware blind spot | restarts get the restart article, then a factory reset | on the camera at 2.1.0 the cause is a firmware bug it never checks |
| P2 misread issue | a picture freeze is sometimes read as a network drop (35%) | it gets the network article |
| P3 too many questions | the app cannot find the device: three questions first | impatient customers leave |
| P4 repeat | will not power on: the restart article, often twice (70%) | the second offer is a repeat |
| P5 a correct hand-off | damaged goes to a replacement early; a missing part gets an article first | the early hand-off is right and not defeat; the article first is wrong |
| Decoy | setup questions take two questions and an article | long, and it succeeds: long is not bad |

### Outcomes and the scorecard

A conversation ends `resolved` (the customer confirmed), `handed_off` (`handoff_required` says whether policy required
it), `asked_for_person` or `abandoned`. Defeat is asking for a person, or a hand-off policy did not require.

| Score | From | In the graph |
|---|---|---|
| outcome, defeat, turns, clarifying questions, repeated actions | the record | yes |
| quality, 0 to 100 | the outcome's value less penalties for turns, questions and repeats | yes |
| satisfaction, 1 to 5 | about a quarter answer, unhappy customers more often | yes, as `csat`, empty when unanswered |
| repeat contact within 7 days | the same customer's next conversation | yes |
| right first action, best path over actual path | the answer key | no |
| quality with the answer key's parts | quality, right first action, path efficiency | no |

The weights are in `lab/packs/next_action/scorecard.yaml` and are the owner's to set.

### The data, measured

Seed 42, `default`, regenerated from the frames of the walk (`data_summary.json` in the walk's results):

| | |
|---|---|
| Conversations, turns, customers, devices | 700 · 2,006 · 400 · 588 |
| Outcomes | resolved 54.6% · handed off 22.3% · asked for a person 13.6% · abandoned 9.6% |
| Defeat · mean quality · survey answered | 23.9% · 68.4 · 22.7% |
| Repeat contact within 7 days | 18.1%: 47.0% after a bad outcome, 3.6% after a good one |
| Defeat by pattern (n) | P1 52.5% (61) · P2 53.1% (32) · P3 25.7% (101) · P4 19.2% (52) · P5 20.3% (123) · decoy 7.9% (63) · none 19.4% (268) |
| The oracle on the same scenarios | resolved 80.4% · required hand-off 19.6% · defeat 0% |

### Time and splits

Conversations start over 90 days. The split is by conversation in time order: the earliest 80% train, the rest test,
and from the test period a named walk-through holdout of 15: the two latest conversations of each planted pattern and
the decoy, then the latest others (decision 70). At seed 42 that is 560 train, 125 test, 15 holdout. `split` is a
property of the `Conversation`.

### Policies and replay

`choose(view) -> action` is the whole policy protocol. The view holds the detected issue, the customer, how often they
came in the last 30 days, the device once looked up, the actions so far with the customer's reaction to each, and the
action mask. Never the true cause, the patience or the outcome. The logged agent, the oracle (the best path), a
random policy, the lookup-table baseline and the learned model all implement it.
`simulate(scenario, policy)` returns one conversation's record. A replay runs another policy on the same scenarios
with the same random numbers, so two policies compare conversation by conversation (decision 62).

## The frames

The generator writes one Parquet file per frame and `generator.json`. The same seed and size give the same bytes. These
columns are the boundary between the data track and the other two.

| Frame | Key | Columns | Graph |
|---|---|---|---|
| `customers` | `customer_id` | `segment`, `since` | yes |
| `products` | `product_id` | `family`, `model_code` | yes |
| `firmware` | `firmware_id` | `product_id`, `version`, `released_at` | yes |
| `assets` | `asset_id` | `customer_id`, `product_id`, `firmware_id`, `serial`, `registered_at` | yes |
| `issues`, `actions`, `articles` | their ids | the catalogues | yes |
| `conversations` | `conversation_id` | `customer_id`, `asset_id`, `stated_issue`, `detected_issue`, times, the observable scores, `split`, `policy` | yes |
| `turns` | `turn_id` | `conversation_id`, `index`, `prev_turn_id`, `action_id`, `article_id`, `reaction`, `at`, `propensity`, `explored` | yes |
| `answer_key` | `conversation_id` | `true_cause`, `pattern`, `best_path`, `best_path_len`, `patience`, `detected_correct`, `seed` | no |
| `scorecard` | `conversation_id` | every score in the table above | no |
| `splits` | `conversation_id` | `split`, `holdout_name`, `time_rank` | yes, as `split` |

Sizes: `default` is 400 customers and 700 conversations, `small` is 80 and 120, for tests.

## One run

A pack run lives in `LAB_DATA_DIR/next_action/runs/<run_id>/`, with the lab's folder layout: the run store, the push store,
the manifest, staged Parquet, artifacts. The lab's own run list never shows it. `next_action_run` (and `POST /api/next-action/runs`)
makes the run and runs every step below but the push on one background thread, answering at once with the run id;
`next_action_status` follows it. One pack run at a time per lab process; a second is refused with 409 (decision 73).
`python -m lab.packs.next_action run` does the same in the foreground.

| Step | What happens | Relate's part |
|---|---|---|
| pull | the conversation graph into a fresh run store | `relate pull --query`, one statement per relationship type and label; Bolt only when the Query API cannot be reached |
| frames | every label and relationship read back | Cypher on the run store, through Arrow |
| embed, map | part B; the two map tables in the run's artifacts | reads the run store; stages the map and each conversation's logged path in the push store |
| dataset, train | part C on training conversations | reads the run store |
| evaluate | replay of test and holdout scenarios, the learned policy's steps in `artifacts/replay.parquet`; skipped, with the reason, when the run names no generator folder | none: the simulator |
| recommend | top actions for test and holdout decision points | stages them, and the replayed paths when there are any, in the push store |
| review | the plan, and customer keys the master graph lacks | `relate push --dry-run` |
| push | after a person confirms, never part of the run | `relate push`, then `NextActionRun` as its own push |

A run from `source: frames` builds its run store from a generator folder, for tests and offline work. The lab's
`Route` names only Relate and Bolt, so such a run has no `routes["pull"]`; its `relate["pull"]` says no Relate pull and
no Neo4j were involved, and the pull step's note says `route frames` (decision 72). The manifest's `relate` field says
what Relate did at each step (decision 64).

## Relate at each step, measured

Wave 0 ran the route on Relate 1.1.0 against a throwaway Neo4j 2026.08.1, on a ten-node graph with the pack's labels;
the commands and their output are in the [wave-0 review](reviews/next-action-wave-0.md). The walk ran it again at the default
size, run `run-20261206T161939Z-59474c` on Neo4j 2026.08.1.

| Claim | Result |
|---|---|
| `relate pull --query` takes labels outside the payments mapping | Holds: wave 0, 10 nodes, 13 relationships, 6 key constraints. The walk: 3,780 nodes, 10,573 relationships, 12 constraints in 21 statements, 8.9 s |
| The store reads back through Arrow | Holds, types kept |
| A push sets properties without touching the rest | Holds: `SET n += row.props`; the customer's properties stayed |
| A relationship between two existing nodes of different labels | Holds: both ends matched by their keys, then `MERGE`. Both labels must be in `--labels` (or use `--types`) |
| `RECOMMENDED` from two runs side by side | Holds with a merge key: a relationship uniqueness constraint in the push store, or `--rel-key`. Without one, one relationship per type per pair |
| A push only of relationships creates no node | **No.** `--types` still merges the end nodes: a Turn the master graph lacked was created bare. The review checks every customer key first |
| A second push changes nothing | Holds: wave 0, every row updated, none created. The walk: 2,990 rows, every one updated, none created; the graph's counts did not move |
| Retract by run id | Holds: wave 0, four Bolt statements; the walk's proof at `small` on a second Neo4j (run `run-20261206T162952Z-6e8c42`): 191 recommendations, 2 clusters and the `NextActionRun` removed and `next_action_*` taken off 120 conversations, after which every node, relationship and constraint hashed the same as straight after the load |

### The walk on the joined pack

The pack on the lab's write-back engine, with the cluster tree and the replay written back, walked once at the default
size: run `run-20261207T002710Z-8222bc` (data seed 42, training seed 42) on a throwaway Neo4j 2026.08.1, one machine, the
commands of "Run it" and the running lab (`LAB_PACKS=fraud,next_action`). The model hash is `7b4d49db7fb105c5` and the
test defeat rates are those of the training-seed-42 column below (logged 0.296, learned 0.048, lookup 0.032).

| Step | Wall time | What |
|---|---|---|
| `generate --size default --seed 42` | 7.5 s | the frames |
| `load` | 48.2 s | 14,354 nodes and relationships created |
| `run --neo4j --answers` | 370.1 s | pull 18.9 s (`relate pull`, 3,780 nodes, 10,573 relationships, 13 constraints, 21 statements); frames 1.8 s; embed 53.5 s; map 56.9 s; train 213.6 s (the model 135.6 s, the no-graph baseline 77.3 s); evaluate 8.1 s; recommend 1.9 s; review 6.8 s |
| the review, through the lab | 2.8 s | 11 entities, 4,567 rows; no customer key missing, no key another run holds |
| the agent's `next_action_apply_push` | 0.8 s | nothing sent: it waits for a person; the whole graph hashed the same |
| a person's push | 14.1 s | 4,568 rows in 12 entities by relate, `NextActionRun` last |
| the push again | 11.2 s | nothing created; the whole graph hashed the same |
| `retract RUN_ID --confirm` | 8.2 s | every node and relationship hashed as before the push (3,781 nodes, 10,573 relationships) |

What the push wrote, by kind:

| Kind | Rows | Created |
|---|---|---|
| `Conversation`: `map_*` and `next_action_*` | 700 | 0 (700 updated) |
| `Turn`, `Action`: keys only, the ends of `RECOMMENDED` and `REPLAY_CHOSE` | 410 · 12 | 0 (all updated) |
| `MapCluster`: 1 root, 11 headline, 33 finer | 45 | 45 |
| `SPLITS_INTO` · `HAS_MEMBER` (one per conversation) | 44 · 700 | 44 · 700 |
| `ReplayStep`, for the 140 test and holdout conversations | 410 | 410 |
| `HAS_REPLAY_STEP` · `REPLAY_NEXT` · `REPLAY_CHOSE` | 410 · 270 · 410 | 410 · 270 · 410 |
| `RECOMMENDED`, the top 3 at 410 decision points (some have fewer than 3 actions allowed) | 1,156 | 1,156 |
| `NextActionRun` | 1 | 1 |

The live suite proves the same loop at `small` on every run (`tests/next_action/test_writeback_live.py`): one root,
every headline cluster under it, one `HAS_MEMBER` per conversation, every test and holdout conversation's replay a
chain from step 1 in order with `REPLAY_CHOSE` on each step, the path texts present, a new run's pull bringing none of
it back, a second push creating nothing and the retract leaving the whole graph as loaded.

## The map

Part B (`lab/packs/next_action/mapping/`, on the lab's own map in `lab/mapping/`, page [10](10-maps-and-gnns.md)),
defaults from the settings on [07](07-what-runs-where.md). The map covers every conversation: it describes the logs and
learns no policy.

1. Node2Vec over the whole conversation graph made homogeneous, 64 wide, seeded, through the lab's own loop
   (`examples/node2vec`), with every conversation's closing turn left out of the walks.
2. One vector per conversation, 155 floats, each block scaled to an L2 norm equal to its weight: the mean Node2Vec
   vector of the actions it took (64, weight 0.5); its first four actions by position (48); its detected issue and its
   stated issue (8 each, weight 2 each); a flag for the two differing (1); the device's family (6) and firmware (20),
   from the conversation's own asset (decision 66). The closing turn is left out: it is the outcome in the agent's own
   words (decision 65). Never its outcome, quality or survey: the clusters must find the failures, not be told them.
3. UMAP to 5 dimensions for clustering, 15 neighbours, minimum distance 0.1, and, separately, to 2 for the picture, with
   its own minimum distance 0.5 and spread 1.5. `map_x` and `map_y` are the 2-D output centred on 0 and
   scaled so the longer side is 2000 wide, after conversations still within 6 units of each other fan out on a small
   spiral, so no two share a spot (page 10 has the measurements behind those three numbers). On the seed-42 data UMAP
   prints "Spectral initialisation failed ... Falling back to random initialisation" once per reduction; the fallback is
   seeded.
4. `sklearn.cluster.HDBSCAN`, minimum cluster size 30 (decision 71), minimum samples 5. Label -1 is noise. The same fit,
   condensed again at a minimum of 10, gives the cluster tree: the root, the headline clusters, and the finer leaves
   below them (page 10). At seed 42: 1, 11 and 33 nodes.
5. Per cluster, and per node of the tree over its full membership: size, defeat rate, mean quality, the common issues,
   the centroid, and one template sentence (the root's reads "All 700 conversations"). Outcomes describe a cluster
   after it is formed. The map step writes the points and the tree to `artifacts/map_points.parquet` and
   `artifacts/map_tree.parquet` (page 10).

Written back, from the two map tables: `map_x`, `map_y` (Bloom's coordinate layout reads them), `map_cluster` (the
headline label, -1 for none), `map_cluster_key`, `map_leaf_key` and `map_cluster_prob` on each `Conversation`; a
`MapCluster` per kept tree node (`member_label` `Conversation`, `level`, `headline`, `label`, `name` such as `All`,
`Cluster 3` or `Cluster 3.2` (page 10), `size`, `map_x`, `map_y` at its centroid, and the summary), `SPLITS_INTO` from each parent to its child, and one `HAS_MEMBER` per conversation, from
the deepest kept node that holds it (the root when none does). With the run spec's `vectors`, each conversation's map
vector goes back as `next_action_embedding`.

### The cluster size, chosen on seed 7

`tools/next_action_map_report.py` scores the map against the answer key, which the map itself never reads. The rule: the
largest minimum cluster size at which P1, P2 and P4 each keep at least 60% of their conversations in one cluster, P1's
and P2's clusters keep a defeat rate above the overall rate, and noise stays at or under 10%. Swept on data seed 7
(`uv run python tools/next_action_map_report.py --size default --seed 7 --min-cluster 10,15,20,30`):

| Min cluster | Clusters | Noise | P1: share in one cluster (size), its defeat | P2 | P4 | Passes |
|---|---|---|---|---|---|---|
| 10 | 33 | 22 (3%) | 68% (38), 84% | 62% (21), 62% | 73% (44), 27% | yes |
| 15 | 26 | 42 (6%) | 68% (38), 84% | 100% (34), 59% | 73% (44), 27% | yes |
| 20 | 17 | 59 (8%) | 68% (38), 84% | 100% (34), 59% | 100% (60), 27% | yes |
| 30 | 12 | 55 (8%) | 68% (38), 84% | 100% (34), 59% | 100% (60), 27% | yes |

Overall defeat on seed 7 is 25%. Every size passes, so 30 is the default. Then once on seed 42 at 30:

| Pattern | n | Its defeat | Share in its main cluster (size) | Purity | That cluster's defeat |
|---|---|---|---|---|---|
| P1 | 61 | 52% | 100% (78) | 78% | 55% |
| P2 | 32 | 53% | 100% (37) | 86% | 46% |
| P3 | 101 | 26% | 100% (104) | 97% | 27% |
| P4 | 52 | 19% | 100% (81) | 64% | 12% |
| P5 | 123 | 20% | 65% (80) | 100% | 28% |
| decoy | 63 | 8% | 92% (60) | 97% | 12% |
| none | 268 | 19% | 35% (94) | 100% | 4% |

11 clusters, no noise, overall defeat 24%. Of each conversation's ten nearest neighbours on the 2-D picture, 96% share
its pattern and 99% its cluster; on the spread picture 95.7% and 99.1%, with no two conversations within 5 units, where
the old picture had 98.7% of them that close (page 10). At size 10 (measured before this choice) P1 had 70% of its conversations in a cluster
of 60 with 72% defeat; at 30 the cluster holds all of P1 but is 78 conversations at 55% defeat, so the blind spot reads
less sharply. The walk's run, from Neo4j through `relate pull`, gave the same 11 clusters and no noise; read back from Neo4j, P1's cluster holds its 61 conversations and 17 other restarts, P2's its 32 and 5 decoy conversations.

## Learning the next best action

Part C (`lab/packs/next_action/model/`).

1. Decision points: every logged turn, with the view just before it (rebuilt through the simulator's own
   `state_from_history`), the action taken, its propensity, and the return: the conversation's `quality` / 100,
   credited to every decision in it, undiscounted (decision 68).
2. The training graph (`graphdata.hetero.to_hetero`, on the lab's `lab.gnn.graph`) holds training conversations only,
   made undirected. The lab's encoder (`lab.gnn.encoder.HeteroEncoder`, page 10): a `HeteroConv` with one `SAGEConv`
   per relation, two layers of 64, mean across relations, residual. A learned vector
   per catalogue node (product, firmware, issue, action, article); customers, assets, conversations and turns start
   from their features. A decision point attaches to its customer and detected issue and, only after a look-up, its
   asset, product and firmware, plus the view's own numbers (step, questions, prior contacts, the last reaction, the
   actions and reactions so far) and per action how often it was taken and how the customer reacted.
3. Each batch of 112 training conversations is scored with those conversations and their turns removed from message
   passing, so a decision never sees its own later turns. Two heads (decision 67): value, squared error against the
   return weighted by min(1 / propensity, 10); behaviour, cross-entropy on the logged action. The policy ranks by value
   plus `LAB_NEXT_ACTION_DEPARTURE_PRICE` (0.05) times the log of the behaviour probability. 50 epochs, Adam at 0.005, CPU,
   one thread, seeded; dropout 0.3 on the node vectors a decision reads; 4 head-only passes after each graph step.
4. The checkpoint, the node vectors and the vocabulary go in the run's artifacts with the model hash, so a live view is
   scored without the run store. The same seed gave the same hash on this machine.
5. Baselines, replayed on the same scenarios with the same random numbers: `logged`; `rule`, the logged rules without
   exploration; `lookup`, a table from (detected issue, step, last action, last reaction) to the best-scoring action;
   `mlp`, the same model with zero GNN layers, which says what the graph adds; and the oracle.
6. Evaluation on test (125) and holdout (15): defeat, resolved, abandoned, quality, `quality_oracle`, right first
   action, best-path agreement, turns, per planted pattern, a paired bootstrap (2,000 resamples) on test, and an
   inverse-propensity estimate on the test logs. The holdout is a walk-through, not a statistic.
7. Written back: the top 3 actions for each test and holdout decision point as `RECOMMENDED` from its `Turn` to the
   `Action`, with `next_action_score`, `next_action_rank` and the model hash. Training conversations get none. When the
   run has a replay, each test and holdout conversation's replayed path goes back beside its logged one, as a chain of
   `ReplayStep` nodes ("What goes back").

### Measured

Data seed 7 first, training seed 42 (`python -m lab.packs.next_action train --frames <seed-7 folder> --evaluate`, run
`run-20261206T155830Z-ba2346`): on test the learned policy cut defeat against the logged agent by 0.120 [−0.224,
−0.024] and lost to the lookup table by 0.096 [+0.032, +0.160]. It beat the logged agent, so no judgment number was
tuned: every setting is as the model track left it.

Then data seed 42 once, test split, three training seeds; each row's interval is the paired bootstrap against the
logged agent, and the logged, rule, lookup and oracle rows do not depend on the training seed:

| Policy | Defeat | Resolved | Quality | Training seed 42 | Training seed 1 | Training seed 2 |
|---|---|---|---|---|---|---|
| logged | 0.296 | 0.536 | 63.1 | | | |
| rule | 0.248 | 0.584 | 68.7 | | | |
| lookup | 0.032 | 0.880 | 95.8 | | | |
| learned (GNN) | 0.048 · 0.048 · 0.088 | 0.856 · 0.824 · 0.800 | 94.2 · 91.1 · 89.4 | −0.248 [−0.336, −0.168] | −0.248 [−0.336, −0.168] | −0.208 [−0.288, −0.128] |
| mlp (no graph) | 0.096 · 0.024 · 0.104 | 0.808 · 0.880 · 0.768 | 88.3 · 95.9 · 87.7 | −0.200 [−0.296, −0.104] | −0.272 [−0.360, −0.192] | −0.192 [−0.280, −0.096] |
| oracle | 0 | 0.904 | 99.0 | | | |

The three cells in a learned or mlp row are training seeds 42, 1 and 2 (runs `run-20261206T160318Z-32fa17`,
`run-20261206T160831Z-2e06c0`, `run-20261206T161336Z-1e2a1a`). Learned minus mlp, defeat: −0.048 [−0.104, 0.000],
+0.024 [−0.016, +0.064], −0.016 [−0.072, +0.040]. Learned minus lookup, defeat: +0.016 [−0.008, +0.048], +0.016
[−0.024, +0.056], +0.056 [+0.016, +0.104]. Test defeat per pattern, logged against learned (seed 42): P1 0.56 → 0
(n 16), P2 0 → 0 (2), P3 0.39 → 0 (18), P4 0.22 → 0.11 (9), P5 0.18 → 0 (11), decoy 0.36 → 0 (11), none 0.22 → 0.09
(58). Training took 160 to 174 s for 50 epochs, the mlp 89 to 93 s more, on a shared machine.

What that says:

- **The learned policy beats the logged agent**, by 0.21 to 0.25 in defeat on test for every training seed, well
  outside the intervals.
- **It does not beat the lookup table.** It ties it on two training seeds and loses on the third; the table's mean is
  better on every one.
- **The graph adds nothing measurable here.** The GNN against the same model without message passing moved by −0.048,
  +0.024 and −0.016 in defeat across the three seeds: the sign changes, and the gap is smaller than the spread across
  training seeds (0.048 to 0.088 for the GNN, 0.024 to 0.104 for the mlp).
- **What it fixed.** P1 (it advises the firmware update after a look-up on the bug device), P3, P5 and the decoy go to
  zero defeat on test, as the lookup table's do. Those are the patterns where the thorough agent's 30% shows the right
  action working in the same detected issue and step. P4 keeps one defeat in nine, as the lookup table does. P2 has two
  test conversations, too few to say; on the holdout one of its two still ends in defeat under the learned policy on
  all three training seeds and under the table, because a freeze read as a network drop looks, in the view, exactly like a network drop until a
  look-up shows a camera. Conversations with no planted pattern are where the learned policy is weakest (0.09 to 0.19
  defeat against the table's 0.05).

The walk's run (training seed 42, the data pulled from Neo4j through `relate pull`, `run-20261206T161939Z-59474c`) trained the same checkpoint, `cb3067c5a8b480c6`, as the run built from the frames, so its table is the training-seed-42 column above.
Since the encoder moved into the lab's core, the same seed trains the same weights under new names, which hash to
`7b4d49db7fb105c5` (the no-graph baseline's `b998fd8f73e50214` to `ac0fb78222a5f91b`); the evaluation is unchanged (page 10).

## What goes back

The pack writes back through the lab's write-back engine (`lab/writeback`, page [01](01-the-round-trip.md)) with one
spec (`lab/packs/next_action/writeback/spec.py`); the tables come from the run's frozen artifacts
(`writeback/tables.py`). The engine stages, reviews, pushes with `NextActionRun` last, resumes, falls back to Bolt only when
the Query API cannot be reached, and retracts by run id, as it does for any example.

| Write | On | Key | From |
|---|---|---|---|
| `map_x`, `map_y`, `map_cluster`, `map_cluster_key`, `map_leaf_key`, `map_cluster_prob` (and `map_run_id`, `map_at`) | every existing `Conversation` | `conversation_id` | `map_points.parquet` |
| `next_action_logged_path` on every one; `next_action_replay_path`, `next_action_replay_outcome` where a replay exists (and `next_action_run_id`, `next_action_at`) | existing `Conversation` nodes | `conversation_id` | the run store's turns, `replay.parquet` |
| `MapCluster` | a new node per kept tree node | `cluster_key`: sha1 of the run id, the lowest member id and the size | `map_tree.parquet` |
| `SPLITS_INTO` | MapCluster to MapCluster, parent to child | the pair | `map_tree.parquet` |
| `HAS_MEMBER` | MapCluster to Conversation, one per conversation | the pair | `map_tree.parquet` |
| `ReplayStep` | a new node per replayed step, with `index` and `reaction` | `step_key`: sha1 of run, conversation and index | `replay.parquet` |
| `HAS_REPLAY_STEP`, `REPLAY_NEXT`, `REPLAY_CHOSE` | Conversation to every step (as `HAS_TURN`), step to the next (as `NEXT`), step to its Action (as `TOOK`) | the pair | `replay.parquet` |
| `RECOMMENDED` | Turn to Action | `next_action_rec_key`: sha1 of run, turn and action (decision 61) | the model |
| `NextActionRun` | one per run, pushed last | `run_id` | the manifest |

A replay exists only for a run from simulated data (`--answers`, or a run from frames), on its test and holdout
conversations; a run without the answer key has no replay, no `ReplayStep` and no replay path, and the screen says so.
Before a push, every `Conversation`, `Turn` and `Action` key in the push store is checked on the master graph, and every
`MapCluster`, `ReplayStep` and `RECOMMENDED` key is checked against other runs; one missing or taken stops it. The push
creates uniqueness constraints on the pack's own three labels only. Staging the same table twice changes nothing,
stamps included. The pull never brings the pack's own nodes or relationships back into a run store, so nothing written
back reaches training (a test holds it).

## Routes and tools

| Route | Tool | In | Out |
|---|---|---|---|
| `POST /api/next-action/runs` | `next_action_run` | a run spec | the run id, queued; the run goes on in the background |
| `GET /api/next-action/runs/{run_id}` | `next_action_status` | run id, optional wait | the manifest |
| `GET /api/next-action/runs/{run_id}/map` | `next_action_map` | run id, or the newest mapped run | clusters with size, defeat rate, quality, issues, place, summary |
| `POST /api/next-action/recommend` | `next_action_recommend` | a live view, or a conversation and step | the top actions, allowed ones only, with the model hash |
| `GET /api/next-action/runs/{run_id}/review` | `next_action_preview_push` | run id | relate's plan, staged counts, missing customer keys |
| `POST /api/next-action/runs/{run_id}/push` | `next_action_apply_push` | the JSON boolean `true` | the push; the tool only asks by default |

The app's Next action screen reads five more, with no tool, each from the run's stores and artifacts and never from
the master graph, in the shapes of `app/src/api/types.ts` (a test holds the field names to it):

| Route | Out | From |
|---|---|---|
| `GET /api/next-action/runs` | every pack run, newest first: status, times, the steps done of those its spec asks for | the manifests |
| `GET /api/next-action/runs/{run_id}/map/points` | each conversation's place, headline cluster, finer cluster, outcome, defeat, issue, split, turns and quality | `map_points.parquet`, `map_tree.parquet`, the run store |
| `GET /api/next-action/runs/{run_id}/map/tree` | every kept tree node with its name and summary | `map_tree.parquet` |
| `GET /api/next-action/runs/{run_id}/conversations?split=test\|holdout` | the split's conversations, each with its replay's outcome or null | the run store, `replay.parquet` |
| `GET /api/next-action/runs/{run_id}/conversations/{conversation_id}` | the logged turns with the model's top three at each, the replay or null, both path texts | the run store, `recommendations.parquet`, `replay.parquet` |

The screen shows itself when `GET /api/next-action/runs` answers 200, so only with the pack on. Its map draws y upward,
as Bloom's coordinate layout does, so the two show the same picture. A run that is not mapped answers 409 on the map
routes; a run without the answer key answers every conversation with `replay: null`, and the screen says there is no
replay.

A review of a run with nothing staged answers 409 "map the run first". A missing map library answers 503 with the install
command. Neither is ever a 500.

## Run it

From a clone of the branch, with a Neo4j you can wipe on `bolt://127.0.0.1:7687` (set `NEO4J_URI`, `NEO4J_QUERY_URI`
and `NEO4J_PASSWORD` for another), `DO_NOT_TRACK=1`, and the lab on `LAB_PORT` with `LAB_PACKS=fraud,next_action` for the last three:

```
uv sync && uv run python tools/install_relate.py
uv run python -m lab.packs.next_action generate --size default --out data/next-action-frames
uv run python -m lab.packs.next_action load --frames data/next-action-frames
uv run python -m lab.packs.next_action run --neo4j --answers data/next-action-frames
uv run python -m lab.packs.next_action review RUN_ID
uv run python -m lab.packs.next_action push RUN_ID --confirm
```

`run` prints the run id first. `review` and `push` go through the running lab (`LAB_PACKS=fraud,next_action uv run
python -m lab serve`), as a person's review and confirm do. `retract RUN_ID --confirm` takes one run's writes back out.

### One database for both examples

Neo4j Community and Aura Free hold one database. Each seed loader stays as strict as before by default; an explicit
option lets it accept the other example's exact labels and relationship types, write-backs included:
`load --frames DIR --alongside fraud` (or `LAB_NEXT_ACTION_SEED_ALONGSIDE=fraud`) beside the demo bank, and
`python -m lab.packs.fraud.generator.load --alongside next_action` (or `LAB_SEED_ALONGSIDE=next_action`) beside this
seed. The next-action data is accepted only with its `NextActionSeed` marker, which its loader writes first. Each pull
names only its own example's labels and types, so neither run reads the other's graph. Measured on Neo4j 2026.08.1
with both `small` seeds: the bank through its loader, this seed refused without the option and loaded with it, a second
load creating nothing, the bank's loader refusing without its option and creating nothing with it, and this seed's pull
equal to its frames (`tests/next_action/test_loader_live.py`). On Aura Free (7 December 2026, beside the bank): refused
without the option, loaded with it in 24 s, loaded again in 24 s creating nothing; the two examples together hold
43,346 nodes and 160,573 relationships, under Aura Free's smaller published limit ([98](98-measured.md)). Decision 84
narrows decisions 52 and 59 to allow this; it waits on the owner.

### A judge's path

From a clone, the same two lines in Git Bash and PowerShell:

```
cp .env.example .env
docker compose -f compose.yaml -f compose.next-action.yaml --profile local up --build
```

`compose.next-action.yaml` is an override, not a profile alone: a profile cannot change a service's environment, and one
`-f` does both jobs. It sets `LAB_PACKS=fraud,next_action` and `LAB_NEXT_ACTION_ANSWERS=/import` on the lab, and adds
`next-action-seed`, which, once the bank's seed and constraints are in, writes the conversation frames
(`LAB_NEXT_ACTION_SEED_SIZE`, default `default`) onto a volume and loads them beside the bank (`--alongside fraud`); the
lab reads the same volume read-only as its answer key. `docker compose --profile local up` is as it was. Wait for
`next-action-seed-1 exited with code 0` (the lab starts before it, as it starts before the bank's seed), then open
`/next-action` and press **Start a run**: the run pulls with `relate pull`, maps, trains, evaluates with the answer key,
recommends and reviews; **Push to the master graph** and its confirm write it back.

Proved once from a clean clone of this branch (`2952c27`) in its own folder, `COMPOSE_PROJECT_NAME=sgl-na-j-judge`, its
own image tag (`LAB_IMAGE`) and host ports, on one Windows machine with Docker Desktop. Docker's address pools there
were used up by other projects, so the proof added a third `-f` that only gives the project's network an explicit
subnet; nothing else differed. Measured:

| Stage | Wall time | What |
|---|---|---|
| `up --build`, the image | about 19 min (1,166 s to the first container) | 917 s of it exporting and unpacking the image; the machine was also running the test suite |
| `generate`, the bank's `seed` | 20 s, 93 s | the bank: 39,565 nodes, 150,000 relationships |
| `next-action-seed` | 124 s | the frames, then 14,354 nodes and relationships created beside the bank |
| **Start a run**, on the screen | 852.7 s | pull 51.4 s by relate; embed 230.8 s; map 289.2 s; train 238.7 s; evaluate 20.3 s; the rest under 6 s each |
| **Push to the master graph**, confirmed | about 13 s | 4,612 rows in 12 entities by relate, `NextActionRun` last |
| `down -v` | 20 s | containers, volumes and network gone; the image removed after |

After the push the database held the bank whole (10,000 `Account`, 120,000 `TX`) beside the conversation graph and its
write-backs (49 `MapCluster` in 1, 11 and 37; 700 `HAS_MEMBER`, one per conversation; 419 `ReplayStep` for 140
conversations; 1,156 `RECOMMENDED`; one `NextActionRun`). The screen at 1280 wide showed every panel from the run (700
dots, 49 tree rows, a held-out conversation with its logged turns, the model's picks and its replay, the plan), and no
element ran past the window. Inside the image (Linux) the same seeds gave another map and model than on the Windows
host in the walk above: 52 conversations as noise and 49 tree nodes where the host had none and 45, model hash
`bb2bcde18dd6debe`, learned test defeat 0.080 where the host had 0.048 (the logged and lookup rows the same). Why is to
measure; the numbers on this page are the host's unless they say otherwise.

Proved again on 7 December 2026 from a clean clone of the finished branch (`66633dd`), with its own project, ports,
image tag and the same subnet file: `up --build` 908 s (Docker rebuilt the dependency layer); the four seed services
ran 8, 27, 18 and 33 s (`next-action-seed` the last); **Start a run** to done in 259 s; **Push to the master graph**, confirmed, 11.5 s for
4,612 rows in 12 entities; `down -v` 16 s ([98](98-measured.md)). The run gave the join's image numbers exactly: 49
tree nodes (1, 11, 37), 52 noise, model `bb2bcde18dd6debe`, 419 replay steps for 140 conversations, 1,156
recommendations. The frames the compose seed wrote are byte for byte the host's. At 1280 wide every screen, the Next
action screen among them, fit the window, and the tree named its rows `Cluster 0` to `Cluster 10`, `Cluster N.k` and
`Noise cluster 1` to `3`.

### Reproducibility

The same seeds give the same frames, map and model on the same machine, but not across platforms. On the Windows host
the walk's run and two reruns on 7 December gave 45 tree nodes (1, 11, 33), no noise and model `7b4d49db7fb105c5`; inside the
lab's Linux image the same seeds gave 49 tree nodes (1, 11, 37), 52 conversations as noise and model
`bb2bcde18dd6debe`. The numbers on this page are the host's unless they say otherwise, and the image's sit beside
them:

| Seeds 42 and 42, `default` | Windows host | Linux image |
|---|---|---|
| Tree nodes: root, headline, finer; noise | 1, 11, 33; 0 | 1, 11, 37; 52 |
| Model hash | `7b4d49db7fb105c5` | `bb2bcde18dd6debe` |
| Test defeat: logged, lookup table, learned | 0.296, 0.032, 0.048 | 0.296, 0.032, 0.080 |

The logged agent and the lookup table do not depend on the map or the model, so they agree. A run that pulled the
same seed from Aura Free into the lab on the host gave the host's 45 nodes and model hash ([98](98-measured.md)):
where the graph comes from does not matter; the machine that computes does. Where the two part, step
by step, is on [10](10-maps-and-gnns.md): the frames and the graph are identical, Node2Vec's vectors differ in the
sixth decimal, UMAP turns that into another layout (it does so even given identical input), and HDBSCAN does not; the
GNN's seeded initial weights already differ in the eighth decimal, and training carries that to another model. On
either machine the lookup table does as well as the learned policy.

### See it in Bloom

Not tried in Bloom by us. After a push: open a scene on the database, search for `Conversation` nodes and load them,
switch the layout to Coordinate and choose `map_x` for x and `map_y` for y (Bloom draws y upward, as the screen's map
does), then style the nodes by `map_cluster` (one colour per headline cluster, -1 for none) or by `outcome`. The
`MapCluster` nodes carry `map_x` and `map_y` at their centroids, so they sit among their members; the hierarchical
layout reads `SPLITS_INTO` and `HAS_MEMBER` from parent to child as a tree. A test or holdout conversation's
`HAS_REPLAY_STEP` chain (`REPLAY_NEXT`, `REPLAY_CHOSE`) sits beside its logged `HAS_TURN` chain (`NEXT`, `TOOK`).

## Settings and dependencies

`LAB_PACKS` and every `LAB_NEXT_ACTION_*` number are on [07](07-what-runs-where.md). scikit-learn and umap-learn are default
dependencies, installed by `uv sync` and in the image (decision 74).

## What is not built or not proven

- Bloom shows the map from the written properties, and nobody has opened it in Bloom.
- The image now carries the map libraries, as default dependencies (decision 74): 1.18 GB compressed and 5.34 GB
  unpacked, built in 860 s with no cache on one busy machine ([98](98-measured.md)). Inside it the same seeds give
  another map and model than on a Windows host; where they part is below ("Reproducibility"), why is to measure.
- Pull and push at the default size were measured on one machine, in the walks above; not at larger sizes. On Aura
  Free one run (from the screen's route, 7 December) pulled through Relate, gave the host's map and model, and pushed
  the tree, the replays and the recommendations ([98](98-measured.md)); its second push and its retract are not
  measured yet, and nobody has opened that run in Bloom yet.
- The learned policy beats the logged agent but not the lookup table, and the graph's part is not measured above the
  noise of training seeds. A larger or harder simulator might change that; it is to measure.
- The inverse-propensity estimate is noisy: with clipped weights it ranged from 0.68 to 3.04 across training seeds on
  test, against a logged mean of 0.63; read it as a check, not a number.

## Where it lives

`lab/packs/next_action/` with its own README table in `lab/packs/next_action/__init__.py`; tests in `tests/next_action/`.
