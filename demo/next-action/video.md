# Next action: the talk track

The second minute of the video, and everything behind it: the story, the graph before and after, who confirms a push,
the commands, how to rehearse and reset, and the four beats. The first minute is the fraud example
([the shot list](../../architecture-docs/video.md)). What the screen shows and the Bloom queries are in
[the guide](README.md).

## The story

**In one line.** Before, the graph holds the conversations. After, it also holds what they mean: which ones are alike,
which kinds go badly, and a path the agent could take instead. You can see all of it in Bloom.

**The problem.** A support team logs every conversation. Anyone can open one, but nobody can see which kinds go badly or
what the agent should do next. That pattern is spread across thousands of conversations, and it lives in the
connections: which device, which firmware, which action came after which.

**Why it is hard today.** The tools that find that kind of pattern (graph embeddings, clustering, graph neural networks)
are Python libraries, not database features. Using them on a Neo4j graph means exporting it and reshaping it, and the
answer then stays in a notebook. Nobody sees it in the graph, and writing it straight back to production with no review
is a risk.

**What the lab does.** It is the round trip between the two:

1. **Pull.** `relate pull` copies the conversation graph into one Relate file for the run. Neo4j is not touched.
2. **Compute on the copy.** Node2Vec gives every node a vector from what it is connected to; each conversation gets one
   vector; UMAP and HDBSCAN turn those into a map and a tree of clusters. A graph neural network learns the next action
   from the training conversations only, and the simulator replays the conversations it never saw.
3. **Review.** A dry run lists every row the push would write.
4. **Push.** A person confirms, and the results go back into Neo4j as nodes, relationships and properties, stamped with
   the run's id, so the run can be taken back out.

**The honest part.** The data is simulated, and on it a simple lookup table picks the next action as well as the graph
model does ([page 09](../../architecture-docs/09-next-best-action.md)). The claim is not that the model is smart. It is
that the whole loop works on a graph, from Neo4j and back into it, with a person's confirm in the middle.

## The graph before

What the seed loader writes, and what a support team's own graph would look like. Counts are the generator's, at the
default size.

```mermaid
flowchart LR
  Customer -- OWNS --> Asset
  Asset -- IS_MODEL --> Product
  Asset -- RUNS_FIRMWARE --> Firmware
  Firmware -- FIRMWARE_OF --> Product
  Customer -- STARTED --> Conversation
  Conversation -- ABOUT_ASSET --> Asset
  Conversation -- REPORTED --> Issue
  Conversation -- DETECTED_AS --> Issue
  Conversation -- HAS_TURN --> Turn
  Turn -- NEXT --> Turn
  Turn -- TOOK --> Action
  Turn -- OFFERED --> Article
```

| Node | Count | What it is |
|---|---|---|
| `Customer` | 400 | A home or small-office customer |
| `Asset` | 588 | One device a customer owns: a router, camera, doorbell, hub, thermostat or plug |
| `Product`, `Firmware` | 6, 20 | The device's model and the firmware it runs |
| `Conversation` | 700 | One help-desk conversation about one device. It carries how it ended (`outcome`), whether it went badly (`defeat`), and a quality score |
| `Issue` | 8 | A kind of problem. `REPORTED` is what the customer said; `DETECTED_AS` is what the agent took it to be. They can differ |
| `Turn` | 2,006 | One step of a conversation: the action the agent took (`TOOK`) and how the customer reacted (`reaction`). `NEXT` chains the turns in order |
| `Action`, `Article` | 12, 40 | What an agent can do (ask a question, look up the device, offer an article, hand off), and the help articles it can offer |

"Went badly" (`defeat`) means the customer asked for a person, or the agent handed off when the help desk's own rules
did not require it.

In Bloom, this graph lets you open any conversation and follow its turns. It does not say which conversations are
alike, which kinds go badly, or what to do next.

## The graph after

The push adds three kinds of node, six kinds of relationship, and properties of its own on the conversations. It never
deletes anything, and never changes a property that was loaded.

```mermaid
flowchart LR
  Root[MapCluster: All] -- SPLITS_INTO --> Head[MapCluster: Cluster 0]
  Head -- SPLITS_INTO --> Fine[MapCluster: Cluster 0.1]
  Fine -- HAS_MEMBER --> Conversation
  Conversation -- HAS_REPLAY_STEP --> ReplayStep
  ReplayStep -- REPLAY_NEXT --> ReplayStep
  ReplayStep -- REPLAY_CHOSE --> Action
  Turn -- RECOMMENDED --> Action
```

| Added | What it is |
|---|---|
| `MapCluster` | One node per group in the cluster tree: `All` at the top, the clusters (`Cluster 0`), and their smaller groups (`Cluster 0.1`). Each carries its `size`, its share that went badly (`defeat_rate`), its most common issue, a one-line `summary`, and its place on the map |
| `SPLITS_INTO` | From a group to each group inside it, so Bloom's hierarchical layout draws the tree |
| `HAS_MEMBER` | From the smallest group that holds a conversation to that conversation: one per conversation |
| `ReplayStep` | One step of the path the model would take, played out in the simulator, on the conversations it never learned from |
| `HAS_REPLAY_STEP`, `REPLAY_NEXT`, `REPLAY_CHOSE` | From the conversation to each step, from each step to the next, and from each step to the action it took. They mirror `HAS_TURN`, `NEXT` and `TOOK`, so the two paths sit side by side |
| `RECOMMENDED` | From each turn of those conversations to the model's top three actions, with `next_action_rank` and `next_action_score` |
| `NextActionRun` | The run that wrote all of this: its id, its model, its counts. Written last |
| On each `Conversation` | `map_x`, `map_y` (its place on the map, for Bloom's coordinate layout), `map_cluster`, and two path texts: `next_action_logged_path` (what the agent did) and, where there is a replay, `next_action_replay_path` and `next_action_replay_outcome` |

The new names are deliberately not `NEXT` or `TOOK`, so a later pull can never mistake a replayed step for a logged one,
and nothing the push writes is pulled back into a run's training data.

## Who confirms a push

By default, nothing reaches Neo4j until a person confirms. There are three ways in, and all of them meet the same rule:

- **The screen.** Review and push, then **Push to the master graph**, then **Confirm and push**.
- **The command line.** `python -m lab.packs.next_action push RUN_ID --confirm` prints the dry run and pushes. Typing
  `--confirm` is the person's confirm; without it, nothing is sent.
- **An agent.** Through the lab's MCP tools an agent can run everything: `next_action_run`, `next_action_status`,
  `next_action_map`, `next_action_recommend` and `next_action_preview_push`. Its `next_action_apply_push` records that
  it asked and sends nothing. The screen then says an agent asked, and a person confirms.

For an unattended job (CI, a nightly run), `LAB_PERSON_CONFIRMS=0` lets the agent's `next_action_apply_push` push by
itself. It is off by default, and the video does not use it. Any push, however it was made, comes back out with one
command (below).

## Without the screen

Every step is a command. `review` and `push` go through the running lab (`python -m lab serve` with
`LAB_PACKS=fraud,next_action`); the others run on their own. In the compose stack, put `docker compose exec lab` in
front.

```
python -m lab.packs.next_action generate --size default --seed 42 --out FRAMES
python -m lab.packs.next_action load --frames FRAMES --alongside fraud
python -m lab.packs.next_action run --neo4j --answers FRAMES
python -m lab.packs.next_action review RUN_ID
python -m lab.packs.next_action push RUN_ID --confirm
python -m lab.packs.next_action retract RUN_ID --confirm
```

`generate` writes the simulated conversations and their answer key to a folder. `load` puts them in Neo4j (with
`--alongside fraud` when the demo bank is already there). `run` pulls, maps, learns, replays and prepares the dry run,
and prints the run id. `review` prints the dry run. `push` writes it back. `retract` takes it out again.

## Rehearse, reset, record

A push can be taken back out exactly, so rehearse as often as you like:

1. **Rehearse.** Push from the screen and check the result in Bloom.
2. **Reset.** `python -m lab.packs.next_action retract RUN_ID --confirm`. It takes seconds and removes everything the run
   wrote: the cluster nodes, the replayed steps, the recommendations, the run node and the properties on the
   conversations. The loaded graph stays exactly as it was, and so do your Bloom perspective and saved phrases. The run
   stays on the screen with its push waiting.
3. **Record.** Push the same run again on camera. It writes the same rows.

## Before recording

One Aura instance holds both examples, so both minutes use one database.

- **Load it once**, with the Aura instance's four `NEO4J_*` lines in `.env`: the demo bank with
  `python -m lab.packs.fraud.generator.load --size small`, then the conversations beside it with the `generate` and
  `load --alongside fraud` commands above.
- **Start the lab** with `LAB_PACKS=fraud,next_action` and `LAB_NEXT_ACTION_ANSWERS=FRAMES` (the folder `generate`
  wrote) in the same `.env`: `python -m lab serve`, then <http://localhost:8000>.
- **Fraud, off camera.** Run the fraud loop once so the search has its first pass. Do not push it.
- **Next action, off camera.** Open Next action and **Start a run** (a few minutes). Do not push it, or push it to
  rehearse and then reset as above. On camera the run is done and its push is waiting.
- **Bloom.** Open Explore on the instance. Set captions and add the four saved phrases from
  [the guide](README.md#bloom): "cluster tree", "cluster $name", "the map", "conversation $id".
- **Pick the conversation for beats 5 and 8:** a test conversation that went badly and whose replay ended resolved,
  from the worst cluster. On the seed-42 run on a Windows host, `CV-00567` in `Cluster 0.1`: the agent offered the
  restart article, walked through a factory reset and handed off; the model's path looks up the device, advises a
  firmware update, checks the power supply and confirms it resolved.
- **Browser** at 1280 by 800: the lab in one tab, Bloom in the next.

## The four beats

| # | Time | On screen | Clicks | Voice-over |
|---|---|---|---|---|
| 5 | 1:00 to 1:12 | Before, in Bloom | "conversation CV-00567": the conversation, its turns and their actions | "Same database, second example: support conversations, turn by turn. You can open any one. You can't see which kinds go badly, or what the agent should do next." |
| 6 | 1:12 to 1:27 | The lab | Next action: the run, every step done. The map. The clusters: the worst row lights up on the map | "The lab pulls them into a Relate file, learns a vector for each from the graph around it, and maps them. Conversations that went alike sit together, and this group goes badly more than half the time." |
| 7 | 1:27 to 1:42 | One conversation, then the push | One conversation, CV-00567: what the agent did beside what the model would do. Review and push: Push to the master graph, Confirm and push | "What the agent did, and the path the model would take from the same start. A dry run, one confirm, and it goes back into Neo4j." |
| 8 | 1:42 to 2:00 | After, in Bloom | "cluster tree", hierarchical layout; expand Cluster 0 to its conversations. "conversation CV-00567" again: the replayed steps beside the logged turns | "Now the graph holds what the conversations mean: which are alike, which go badly, and a path to try. Built with Relate by Neo4j." |

## Notes

- Beat 6 can show the map in Bloom instead of the lab: "the map", select all, Coordinate layout on `map_x` and `map_y`.
  It draws the lab's map, the same way up. Use it if the cut has room.
- Beat 7 can swap the screen for the agent: Claude Code with the lab's MCP tools starting the run and asking for the
  push, and the screen saying an agent asked. Ten seconds, if the cut allows it.
- Say "Built with Relate by Neo4j". No Neo4j logo, and nothing that implies an endorsement.
- Say nothing about how good the model is: no accuracy, no rates of the model's own. The cluster's share that went badly
  describes the logged data, not the model.
