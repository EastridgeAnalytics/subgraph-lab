# 06 · The app and the agent

Two ways in. People use the app. Agents read through Relate's own MCP server and act through the lab's tools. An
agent can ask for the push; a person confirms it.

```mermaid
flowchart LR
  person["A person"]
  app["The app<br/>React 18 · Vite · TypeScript · Tailwind"]
  cli["python -m lab push"]
  api["FastAPI<br/>port 8000 · REST and the lab's MCP tools"]
  agent["An agent<br/>Claude Code or another, with Relate's skill installed"]
  rmcp["Relate's MCP server<br/>get_schema · read_cypher<br/>--read-only=live"]
  store[("Relate store")]
  master[("Master graph")]
  person --> app --> api
  person --> cli --> api
  agent -->|"asks for the push"| api
  agent --> rmcp --> store
  api --> store
  api -->|"the confirmed push"| master
```

## The rules for every screen

- **One decision per screen.**
- **A default in every field.**
- **An estimate before anything slow runs.**
- **A "show code" button with the recipe and the Python behind what the screen just did.**

## The screens

| Screen | What you do there | When |
|---|---|---|
| Connect | Paste an Aura URI and password, or pick the bundled Neo4j. The lab tests it and says which pull route it will use | MVP |
| Slice | By labels, types and a time window; by Cypher; or by search with `k` and `h`. See the hits, the size and the memory before anything moves | MVP |
| Models | Pick models and risk factors: TGN, LPFormer, Node2Vec, the rule factors, the velocity forecast. Read each one's code or YAML. Set weights and thresholds | MVP |
| Run | One bar per step with live counts. A failed step says what failed and offers to resume | MVP |
| Results | Two tabs, accounts and communities. Open a community: its members on a graph, its score and the parts of it, the summary with its source, the evidence, and "communities like this one". Confirmed, false positive or needs more on every row | MVP |
| Review and push | The dry-run plan and the lab's delta, grouped by kind, with one confirm button. When an agent asked for the push, a notice says when | MVP |
| Timeline | A slider that re-queries Relate "as of t" on the server | MVP. The in-browser version is 1.1 |
| History | Every run with its recipe and counts. Pick two to compare | Later |
| Next action | Only with `LAB_PACKS=fraud,next_action`. What the page shows and how to read it, in plain words; start a run, each step with a plain line and its raw counts under Details; the conversations' map; the cluster tree, each node by its name (`Cluster 3`, `Cluster 3.2`); a held-out conversation with the agent's turns, the model's top three at each, and its replay; the review; Push to the master graph and its confirm; then how to check the run in Neo4j, the guide's Bloom and Browser queries with this run's numbers ([09](09-next-best-action.md), [`demo/next-action/`](../demo/next-action/README.md)) | The `next-action` branch |

Run, Results, Review and push and Timeline each show one run. It is the run named by `?run=` in the address, else
the run this browser last used, else one from the lab's list: the newest finished run for Results and Timeline, the
newest of any state for Run, and a notice says the app picked it. Review and push never picks. It lists the recent
runs and waits, so a push is only ever on a run a person chose (decision 55). The run on screen becomes this
browser's run, and the address always names it.

The test the app is held to: someone who has never seen it gets from `docker compose up` to a reviewed push on
the seed data in 15 minutes. A script walks it in a browser, and [98](98-measured.md) has its time. A person's time
is not measured yet.

## The agent

Point Claude Code, or any agent that reads a repo, at this folder: `CLAUDE.md` and [the index of these pages](README.md)
say what to read first. Install Relate's skill with `relate skill install`. Connect the agent to two MCP servers:
Relate's, serving the lab's store read-only and following the lab's writes, and the lab's. With the lab running they
are at `http://localhost:7475/mcp` and `http://localhost:8000/mcp` by default. The two long tools queue their work and
answer at once; the agent polls `run_status` (decision 38). Its last step asks for the push, and a person confirms
it (decision 54, below). A recorded session is [`demo/agent.md`](../demo/agent.md), and [`demo/agent/`](../demo/agent/)
holds the config it ran with. To read the demo store alone, with no lab running:

```
relate serve --database demo/store.rl --mcp stdio --read-only
```

| The lab's tool | Does |
|---|---|
| `egress` | Queue a fresh run: pull a slice from the master graph into a new store, then its first pass. Answers at once with the run id |
| `run_status` | The run's manifest: each step's status, counts and note. An agent polls it after `egress` and `score` |
| `search_slice` | Hybrid search plus hops; returns the hits, the size and the memory |
| `score` | Queue the models, factors, policy, communities and summaries on the slice. Answers at once |
| `preview_push` | The dry-run plan plus the delta |
| `apply_push` | Ask for the push. Fails unless `confirm` is the JSON boolean `true` (decision 50), and without a review newer than the last thing staged (decision 37). Then it records when it asked and sends nothing; a person confirms (decision 54). With `LAB_PERSON_CONFIRMS` off it pushes |
| `explain_alert` | The evidence object for an account or a community |
| `describe_alert` | Store a summary for an account or a community, after the checks |
| `graph_diff` | What changed between two runs |

- **The agent reads the subgraph and the evidence through Relate's `read_cypher`. It never writes to the store directly.**
- **By default no tool writes to the master graph. `apply_push` asks for the push and a person confirms it.** With
  `LAB_PERSON_CONFIRMS` off, for CI and unattended runs, `apply_push` pushes, the only tool that can.
- **Whatever the agent writes through `describe_alert` passes the same checks as the API's summaries.**
- With `LAB_PACKS=fraud,next_action` the next-best-action pack adds six tools of its own, named `next_action_*`, under the
  same rules, and five read-only routes for its screen ([09](09-next-best-action.md), decision 57). With the fraud
  example alone, the default, the nine above are all there is.

## A person confirms

An agent's `apply_push` records on the run's manifest when it asked, and Review and push says so above the delta. A
person confirms there, or on the command line:

```
python -m lab push RUN_ID                                    # print the review; send nothing
python -m lab push RUN_ID --confirm                          # print the review, then push
docker compose exec lab python -m lab push RUN_ID --confirm  # the same, inside the lab's container
```

The command talks to the running lab over HTTP, through the routes the screen uses, so it meets the same refusals.
It prints the screen's sentence, the plan, the delta, and when an agent asked. It exits 0 when the push lands or
when it only printed the review, 1 when the push stops part way, and 2 when the lab refuses or cannot be reached.

## Where it lives

`app/` for the screens. `lab/api/` for the core's routes, the MCP server, the worker and the push's person's door
(`ops.py`); `lab/packs/fraud/api/` for the fraud example's routes, its nine MCP tools and the push command (`push_cli.py`);
`lab/packs/next_action/api/` for the next-action example's routes and tools, and the five its screen reads.
