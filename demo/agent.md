# An agent finds the ring

Gave Claude Code (Sonnet) two MCP servers, the lab's and Relate's, and nothing else. The task, in plain words: find
the riskiest ring among accounts active since 20 October 2026 and explain it. It found R0006, the planted ring a
person finds in [the walkthrough](README.md). On the way it pulled a slice, searched it, scored it, read the
communities through Relate, wrote a summary the lab checked, read the dry run and asked for the push, which waits
for a person to confirm it. 14 turns, 1.2 minutes.

This page is rendered from the session's log, [`agent/session.jsonl`](agent/session.jsonl), by
[`build_agent.py`](build_agent.py). Nobody edits it by hand.

## The guardrails

None of these rely on the prompt. Each is a flag or a check in the lab's code.

- **Two MCP servers, no other tools.** No shell, no files, no web. The flags in `run.py` turn the rest off, and it
  keeps a log only when the session had the two servers' tools and nothing else.
- **Reads go through Relate's MCP server, read-only.** `relate serve --read-only=live` follows the lab's writes and
  refuses any write sent through it.
- **Actions go through the lab's nine tools.** The long ones queue their work and answer at once. `run_status`
  waits for them.
- **The agent can only ask for the push. A person confirms it.** `apply_push` needs `confirm` set to the JSON
  boolean `true` (a string or a number is refused, decision 50) and a `preview_push` newer than the last thing
  staged. Then it sends nothing. A person reads the same review, Relate's dry run plus the lab's own delta, and
  confirms it in the app or with `python -m lab push` (decision 54). `LAB_PERSON_CONFIRMS=0` lets the tool push,
  for unattended runs.
- **The agent's summary gets the same checks as the API's.** Every number has to be in the evidence, every member it
  names has to be a member, and no verdict words. A summary that fails is replaced by the template, and the tool
  says why. Here the first text failed on two numbers from dates the evidence does not hold; the second passed and
  was stored.

## Run it yourself

With the lab running (`docker compose --profile local up`, or `uv run python -m lab serve`) and Claude Code
installed, from the repo root, in any shell:

```
uv run python demo/agent/run.py      # the prompt is demo/agent/prompt.md; the ports come from .env, as Compose's do
uv run python demo/build_agent.py    # this page, from the new log
uv run python -m lab push RUN_ID --confirm   # a person confirms the push the agent asked for, or in the app
```

Relate's server starts once the lab has a pulled run to serve. On a fresh stack, make one run first (Slice, then Run
in the app); a session that starts with Relate's server down is kept beside the log as `.part`, not written over it.

## The session

Model `claude-sonnet-5-5`. MCP servers: `lab` connected, `relate` connected. Tools the agent had: 11 from the two servers, and nothing else. 14 turns, 1.2 minutes.

The run it made, from the lab's manifest ([`agent/manifest.json`](agent/manifest.json)): `run-20261202T060057Z-bed9ed`, pulled by `relate` and not pushed when the manifest was saved.

| step | status | counts |
|---|---|---|
| pull | done | nodes 28,677, relationships 30,882, constraints 4 |
| indexes | done | indexes 4, created 4 |
| first_pass | done | accounts 7,254, embeddings 7,254, summaries 7,254 |
| slice | done | hits 20, hops 1, accounts 103 |
| models | skipped |  |
| score | done | accounts 103, alerts 21, factors 7 |
| communities | done | communities 9, community_members 38, largest 7 |
| summaries | done | summaries 30, from_api 0, from_template 30 |
| stage | done | accounts 103, communities 11, members 48 |
| review | done | entities 5, rows 192, new_alerts 21 |
| push | pending |  |

**1. `egress`** on `lab`

```json
{
  "recipe": {
    "name": "agent-demo",
    "pull": {
      "mode": "schema",
      "since": "2026-10-20T00:00:00Z"
    },
    "models": [
      "node2vec",
      "communities",
      "velocity"
    ],
    "summaries": true
  }
}
```

`run_id`: run-20261202T060057Z-bed9ed · `status`: queued

<details><summary>The whole result</summary>

```
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "status": "queued",
  "nodes": null,
  "relationships": null,
  "route": null
}
```

</details>

**2. `run_status`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "wait_seconds": 240
}
```

Run `done`.

| step | status | counts |
|---|---|---|
| pull | done | nodes 28,677, relationships 30,882, constraints 4 |
| indexes | done | indexes 4, created 4 |
| first_pass | done | accounts 7,254, embeddings 7,254, summaries 7,254 |
| slice | skipped |  |
| models | skipped |  |
| score | pending |  |
| communities | pending |  |
| summaries | pending |  |
| stage | pending |  |
| review | pending |  |
| push | pending |  |

<details><summary>The whole result</summary>

```
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "recipe_hash": "48044ee5511e0a38",
  "created_at": "2026-12-02T06:00:57.925438Z",
  "finished_at": null,
  "status": "done",
  "routes": {
    "pull": "relate"
  },
  "fallbacks": [],
  "steps": [
    {
      "name": "pull",
      "status": "done",
      "started_at": "2026-12-02T06:00:57.937534Z",
      "finished_at": "2026-12-02T06:01:03.012213Z",
      "counts": {
        "nodes": 28677,
        "relationships": 30882,
        "constraints": 4
      },
      "note": "route relate, 4.9s"
    },
    {
      "name": "indexes",
      "status": "done",
      "started_at": "2026-12-02T06:01:03.012937Z",
      "finished_at": "2026-12-02T06:01:03.066646Z",
      "counts": {
        "indexes": 4,
        "created": 4
      },
      "note": null
    },
    {
      "name": "first_pass",
      "status": "done",
      "started_at": "2026-12-02T06:01:03.067812Z",
      "finished_at": "2026-12-02T06:01:43.319076Z",
      "counts": {
        "accounts": 7254,
        "embeddings": 7254,
        "summaries": 7254,
        "graph_nodes": 28677,
        "graph_edges": 30786,
        "embedding_dim": 64,
        "write_batches": 1
      },
      "note": "40.3s"
    },
    {
      "name": "slice",
      "status": "skipped",
      "started_at": null,
      "finished_at": null,
      "counts": {},
      "note": "the recipe does not ask for it"
    },
    {
      "name": "models",
      "status": "skipped",
      "started_at": null,
      "finished_at": null,
      "counts": {},
      "note": "the recipe does not ask for it"
    },
    {
      "name": "score",
      "status": "pending",
      "started_at": null,
      "finished_at": null,
      "counts": {},
      "note": null
    },
    {
      "name": "communities",
      "status": "pending",
      "started_at": null,
      "finished_at": null,
      "counts": {},
... 41 more lines
```

</details>

**3. `search_slice`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "search": {
    "text": "new accounts sharing one device and address",
    "k": 20,
    "hops": 1
  }
}
```

20 hits, 1 hop. The slice around them: 372 nodes, 431 relationships, 0.5 MB, under the cap of 200,000: True. Top five by fused rank: A0000897 (vector and fulltext), A0001287 (vector and fulltext), A0001723 (vector and fulltext), A0001818 (vector and fulltext), A0005373 (vector and fulltext).

<details><summary>The whole result</summary>

```
{
  "mode": "search",
  "hits": [
    {
      "key": "A0000897",
      "rrf": 0.03252247488101534,
      "found_by": [
        "vector",
        "fulltext"
      ]
    },
    {
      "key": "A0001287",
      "rrf": 0.03252247488101534,
      "found_by": [
        "vector",
        "fulltext"
      ]
    },
    {
      "key": "A0001723",
      "rrf": 0.03229166666666666,
      "found_by": [
        "vector",
        "fulltext"
      ]
    },
    {
      "key": "A0001818",
      "rrf": 0.03229166666666666,
      "found_by": [
        "vector",
        "fulltext"
      ]
    },
    {
      "key": "A0005373",
      "rrf": 0.031746031746031744,
      "found_by": [
        "vector",
        "fulltext"
      ]
    },
    {
      "key": "A0001833",
      "rrf": 0.015384615384615385,
      "found_by": [
        "fulltext"
      ]
    },
    {
      "key": "A0007108",
      "rrf": 0.015384615384615385,
      "found_by": [
        "vector"
      ]
    },
    {
      "key": "A0004915",
      "rrf": 0.015151515151515152,
      "found_by": [
        "fulltext"
      ]
    },
    {
      "key": "A0006881",
      "rrf": 0.015151515151515152,
      "found_by": [
        "vector"
      ]
    },
    {
      "key": "A0000171",
      "rrf": 0.014925373134328358,
      "found_by": [
        "fulltext"
      ]
    },
    {
      "key": "A0003687",
... 77 more lines
```

</details>

**4. `score`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed"
}
```

`run_id`: run-20261202T060057Z-bed9ed · `status`: queued

<details><summary>The whole result</summary>

```
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "status": "queued",
  "accounts_scored": null,
  "alerts": null,
  "communities": null,
  "manifest": {
    "run_id": "run-20261202T060057Z-bed9ed",
    "recipe_hash": "48044ee5511e0a38",
    "created_at": "2026-12-02T06:00:57.925438Z",
    "finished_at": null,
    "status": "running",
    "routes": {
      "pull": "relate"
    },
    "fallbacks": [],
    "steps": [
      {
        "name": "pull",
        "status": "done",
        "started_at": "2026-12-02T06:00:57.937534Z",
        "finished_at": "2026-12-02T06:01:03.012213Z",
        "counts": {
          "nodes": 28677,
          "relationships": 30882,
          "constraints": 4
        },
        "note": "route relate, 4.9s"
      },
      {
        "name": "indexes",
        "status": "done",
        "started_at": "2026-12-02T06:01:03.012937Z",
        "finished_at": "2026-12-02T06:01:03.066646Z",
        "counts": {
          "indexes": 4,
          "created": 4
        },
        "note": null
      },
      {
        "name": "first_pass",
        "status": "done",
        "started_at": "2026-12-02T06:01:03.067812Z",
        "finished_at": "2026-12-02T06:01:43.319076Z",
        "counts": {
          "accounts": 7254,
          "embeddings": 7254,
          "summaries": 7254,
          "graph_nodes": 28677,
          "graph_edges": 30786,
          "embedding_dim": 64,
          "write_batches": 1
        },
        "note": "40.3s"
      },
      {
        "name": "slice",
        "status": "done",
        "started_at": "2026-12-02T06:01:45.109067Z",
        "finished_at": "2026-12-02T06:01:45.609570Z",
        "counts": {
          "hits": 20,
          "hops": 1,
          "accounts": 103,
          "nodes": 372,
          "relationships": 431,
          "memory_bytes": 555736
        },
        "note": null
      },
      {
        "name": "models",
        "status": "skipped",
        "started_at": null,
        "finished_at": null,
        "counts": {},
        "note": "the recipe does not ask for it"
      },
      {
... 55 more lines
```

</details>

**5. `run_status`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "wait_seconds": 240
}
```

Run `done`.

| step | status | counts |
|---|---|---|
| pull | done | nodes 28,677, relationships 30,882, constraints 4 |
| indexes | done | indexes 4, created 4 |
| first_pass | done | accounts 7,254, embeddings 7,254, summaries 7,254 |
| slice | done | hits 20, hops 1, accounts 103 |
| models | skipped |  |
| score | done | accounts 103, alerts 21, factors 7 |
| communities | done | communities 9, community_members 38, largest 7 |
| summaries | done | summaries 30, from_api 0, from_template 30 |
| stage | done | accounts 103, communities 9, members 38 |
| review | pending |  |
| push | pending |  |

<details><summary>The whole result</summary>

```
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "recipe_hash": "48044ee5511e0a38",
  "created_at": "2026-12-02T06:00:57.925438Z",
  "finished_at": null,
  "status": "done",
  "routes": {
    "pull": "relate"
  },
  "fallbacks": [],
  "steps": [
    {
      "name": "pull",
      "status": "done",
      "started_at": "2026-12-02T06:00:57.937534Z",
      "finished_at": "2026-12-02T06:01:03.012213Z",
      "counts": {
        "nodes": 28677,
        "relationships": 30882,
        "constraints": 4
      },
      "note": "route relate, 4.9s"
    },
    {
      "name": "indexes",
      "status": "done",
      "started_at": "2026-12-02T06:01:03.012937Z",
      "finished_at": "2026-12-02T06:01:03.066646Z",
      "counts": {
        "indexes": 4,
        "created": 4
      },
      "note": null
    },
    {
      "name": "first_pass",
      "status": "done",
      "started_at": "2026-12-02T06:01:03.067812Z",
      "finished_at": "2026-12-02T06:01:43.319076Z",
      "counts": {
        "accounts": 7254,
        "embeddings": 7254,
        "summaries": 7254,
        "graph_nodes": 28677,
        "graph_edges": 30786,
        "embedding_dim": 64,
        "write_batches": 1
      },
      "note": "40.3s"
    },
    {
      "name": "slice",
      "status": "done",
      "started_at": "2026-12-02T06:01:45.109067Z",
      "finished_at": "2026-12-02T06:01:45.609570Z",
      "counts": {
        "hits": 20,
        "hops": 1,
        "accounts": 103,
        "nodes": 372,
        "relationships": 431,
        "memory_bytes": 555736
      },
      "note": null
    },
    {
      "name": "models",
      "status": "skipped",
      "started_at": null,
      "finished_at": null,
      "counts": {},
      "note": "the recipe does not ask for it"
    },
    {
      "name": "score",
      "status": "done",
      "started_at": "2026-12-02T06:01:46.702310Z",
      "finished_at": "2026-12-02T06:01:48.556368Z",
      "counts": {
        "accounts": 103,
... 86 more lines
```

</details>

**6. `get_schema`** on `relate`

```json
{}
```

Labels with counts: Account 7,254, Address 7,133, Device 7,133, Email 7,157, RiskCommunity 9. Relationship types: HAS_ADDRESS, HAS_EMAIL, IN_RISK_COMMUNITY, TX, USES_DEVICE.

<details><summary>The whole result</summary>

```
{
  "Account": {
    "count": 7254,
    "properties": {
      "account_id": {
        "type": "String"
      },
      "lab_summary": {
        "type": "String"
      },
      "opened": {
        "type": "Temporal"
      },
      "risk_embedding": {
        "type": "List"
      }
    },
    "relationships": {
      "HAS_ADDRESS": {
        "direction": "out",
        "labels": [
          "Address"
        ]
      },
      "HAS_EMAIL": {
        "direction": "out",
        "labels": [
          "Email"
        ]
      },
      "IN_RISK_COMMUNITY": {
        "direction": "out",
        "labels": [
          "RiskCommunity"
        ]
      },
      "TX": {
        "direction": "out",
        "labels": [
          "Account"
        ],
        "properties": {
          "amount": {
            "type": "Float"
          },
          "ts": {
            "type": "Temporal"
          },
          "tx_id": {
            "type": "String"
          }
        }
      },
      "USES_DEVICE": {
        "direction": "out",
        "labels": [
          "Device"
        ]
      }
    },
    "type": "node"
  },
  "Address": {
    "count": 7133,
    "properties": {
      "address_id": {
        "type": "String"
      }
    },
    "type": "node"
  },
  "Device": {
    "count": 7133,
    "properties": {
      "device_id": {
        "type": "String"
      }
    },
    "type": "node"
  },
... 34 more lines
```

</details>

**7. `read_cypher`** on `relate`

```cypher
MATCH (c:RiskCommunity) RETURN c.community_key AS community_key, c.size AS size, c.score AS score, c.summary AS summary ORDER BY c.score DESC LIMIT 5
```

| community_key | score | size | summary |
|---|---|---|---|
| 71be0ffa095edf1cbedb0e608683ce0be2a34f3b | 0.8436 | 5 | This community has 5 accounts and scores 0.84, ranking 1 of 9 communities in the slice; its members share address AD0000896 (5 members) and device D0000896 (... |
| 197c461e3578ac5d96f9c59a3636672ebdb131f8 | 0.7742 | 6 | This community has 6 accounts and scores 0.77, ranking 2 of 9 communities in the slice; its members share address AD0000171 (6 members) and device D0000171 (... |
| 17ba28dcd485fc1215a858be83dd4f34ece9ae0e | 0.7178 | 7 | This community has 7 accounts and scores 0.72, ranking 3 of 9 communities in the slice; its members share address AD0000350 (7 members) and device D0000350 (... |
| 8b0d62d8fb56e9a028f38b7541f5fac6a11f4a6d | 0.6785 | 3 | This community has 3 accounts and scores 0.68, ranking 4 of 9 communities in the slice; its members share address AD0000501 (3 members) and device D0000501 (... |
| f7eac8c7e8794d949757f20ef7b5e188ffd4deeb | 0.2755 | 4 | This community has 4 accounts and scores 0.28, ranking 5 of 9 communities in the slice; its members share address AD0003435 (4 members) and device D0003435 (... |

<details><summary>The whole result</summary>

```
{
  "columnTypes": [
    "STRING",
    "INTEGER",
    "FLOAT",
    "STRING"
  ],
  "columns": [
    "community_key",
    "size",
    "score",
    "summary"
  ],
  "elapsed_ms": 0.232788,
  "error": null,
  "execute_ms": 0.154022,
  "lex_parse_ms": 0.010570000000000001,
  "lower_ms": 0.015912,
  "notifications": [],
  "parse_ms": 0.048139,
  "plan": {
    "profiled": false,
    "root": {
      "actual": null,
      "children": [
        {
          "actual": null,
          "children": [],
          "details": "(c:RiskCommunity)",
          "estimated_rows": 9,
          "identifiers": [],
          "operator": "NodeByLabelScan",
          "warnings": []
        }
      ],
      "details": "4 item(s), ordered, limit",
      "estimated_rows": null,
      "identifiers": [],
      "operator": "ProduceResults",
      "warnings": []
    },
    "schema": "relate.plan/v1",
    "statement": "MATCH (c:RiskCommunity) RETURN c.community_key AS community_key, c.size AS size, c.score AS score, c.summary AS summary ORDER BY c.score DESC LIMIT 5"
  },
  "plan_cache": "miss",
  "plan_ms": 0.022156,
  "result_generation_ms": 0.0009620000000000001,
  "rewrite_ms": 0.001226,
  "rows": [
    {
      "community_key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b",
      "score": 0.8435942399999999,
      "size": 5,
      "summary": "This community has 5 accounts and scores 0.84, ranking 1 of 9 communities in the slice; its members share address AD0000896 (5 members) and device D0000896 (5 members); they took in 82,073.13, paid out 27,959.08 and moved 54,190.76 between members; money went round 21 payment cycles among them; payments ran from 2026-10-20 to 2026-10-30; Money in and out of similar size within a day (5 accounts) and New accounts sharing an identifier (5 accounts) fired. A pattern like this could indicate accounts run together rather than by independent customers and money moving in a loop between linked accounts. An innocent explanation to rule out first is a household or a shared computer."
    },
    {
      "community_key": "197c461e3578ac5d96f9c59a3636672ebdb131f8",
      "score": 0.774208,
      "size": 6,
      "summary": "This community has 6 accounts and scores 0.77, ranking 2 of 9 communities in the slice; its members share address AD0000171 (6 members) and device D0000171 (6 members); they took in 80,037.65, paid out 511.29 and moved 42,937.03 between members; money went round 10 payment cycles among them; payments ran from 2026-10-20 to 2026-10-27; New accounts sharing an identifier (6 accounts) and Five or more accounts on one device (6 accounts) fired; the highest scores belong to A0000171, A0003223 and A0003974. A pattern like this could indicate accounts run together rather than by independent customers and money moving in a loop between linked accounts. An innocent explanation to rule out first is a household or a shared computer."
    },
    {
      "community_key": "17ba28dcd485fc1215a858be83dd4f34ece9ae0e",
      "score": 0.71776,
      "size": 7,
      "summary": "This community has 7 accounts and scores 0.72, ranking 3 of 9 communities in the slice; its members share address AD0000350 (7 members) and device D0000350 (7 members); they took in 64,899.53, paid out 420.92 and moved 30,060.39 between members; payments ran from 2026-10-20 to 2026-10-29; New accounts sharing an identifier (7 accounts) and Five or more accounts on one device (7 accounts) fired; the highest scores belong to A0000350, A0001346 and A0001825. A pattern like this could indicate accounts run together rather than by independent customers and a batch of newly opened accounts. An innocent explanation to rule out first is a household or a shared computer, or people who share a home or an office."
    },
    {
      "community_key": "8b0d62d8fb56e9a028f38b7541f5fac6a11f4a6d",
      "score": 0.6784666666666667,
      "size": 3,
      "summary": "This community has 3 accounts and scores 0.68, ranking 4 of 9 communities in the slice; its members share address AD0000501 (3 members) and device D0000501 (3 members); they took in 70.16, paid out 532.19 and moved 0.00 between members; payments ran from 2026-10-20 to 2026-10-26; New accounts sharing an identifier (3 accounts) fired; the highest scores belong to A0001833, A0002239 and A0006090. A pattern like this could indicate accounts run together rather than by independent customers and members that already score high on their own. An innocent explanation to rule out first is a household or a shared computer, or people who share a home or an office."
    },
    {
      "community_key": "f7eac8c7e8794d949757f20ef7b5e188ffd4deeb",
      "score": 0.2755279788818902,
      "size": 4,
      "summary": "This community has 4 accounts and scores 0.28, ranking 5 of 9 communities in the slice; its members share address AD0003435 (4 members) and device D0003435 (4 members); they took in 122.77, paid out 999.20 and moved 382.61 between members; money went round 1 payment cycle among them; payments ran from 2026-10-20 to 2026-10-31. A pattern like this could indicate accounts run together rather than by independent customers and a batch of newly opened accounts. An innocent explanation to rule out first is a household or a shared computer, or people who share a home or an office."
    }
  ],
... 14 more lines
```

</details>

**8. `read_cypher`** on `relate`

```cypher
MATCH (a:Account)-[:IN_RISK_COMMUNITY]->(c:RiskCommunity {community_key:$k}) OPTIONAL MATCH (a)-[:USES_DEVICE]->(d:Device) OPTIONAL MATCH (a)-[:HAS_ADDRESS]->(ad:Address) RETURN a.account_id AS account, d.device_id AS device, ad.address_id AS address
```

| account | address | device |
|---|---|---|
| A0005373 | AD0000896 | D0000896 |
| A0001818 | AD0000896 | D0000896 |
| A0001723 | AD0000896 | D0000896 |
| A0001287 | AD0000896 | D0000896 |
| A0000897 | AD0000896 | D0000896 |

<details><summary>The whole result</summary>

```
{
  "columnTypes": [
    "STRING",
    "STRING",
    "STRING"
  ],
  "columns": [
    "account",
    "device",
    "address"
  ],
  "elapsed_ms": 0.38475899999999996,
  "error": null,
  "execute_ms": 0.284099,
  "lex_parse_ms": 0.009208000000000001,
  "lower_ms": 0.018559,
  "notifications": [
    {
      "category": "PERFORMANCE",
      "code": "Relate.Notification.Statement.MissingIndex",
      "description": "the equality predicate on community_key filters :RiskCommunity without a range index on (:RiskCommunity {community_key})",
      "gql_status": "03C91",
      "operator_id": 3,
      "remedy": "CREATE INDEX relate_RiskCommunity__community_5fkey FOR (n:RiskCommunity) ON (n.community_key)",
      "severity": "INFORMATION",
      "title": "Missing index"
    }
  ],
  "parse_ms": 0.043358,
  "plan": {
    "profiled": false,
    "root": {
      "actual": null,
      "children": [
        {
          "actual": null,
          "children": [
            {
              "actual": null,
              "children": [
                {
                  "actual": null,
                  "children": [],
                  "details": "(c:RiskCommunity)<-[:IN_RISK_COMMUNITY]-(a:Account)",
                  "estimated_rows": null,
                  "identifiers": [],
                  "operator": "Expand",
                  "warnings": [
                    {
                      "category": "PERFORMANCE",
                      "code": "Relate.Notification.Statement.MissingIndex",
                      "description": "the equality predicate on community_key filters :RiskCommunity without a range index on (:RiskCommunity {community_key})",
                      "gql_status": "03C91",
                      "remedy": "CREATE INDEX relate_RiskCommunity__community_5fkey FOR (n:RiskCommunity) ON (n.community_key)",
                      "severity": "INFORMATION",
                      "title": "Missing index"
                    }
                  ]
                }
              ],
              "details": "(a)-[:USES_DEVICE]->(d:Device), optional",
              "estimated_rows": null,
              "identifiers": [],
              "operator": "Optional(Expand)",
              "warnings": []
            }
          ],
          "details": "(a)-[:HAS_ADDRESS]->(ad:Address), optional",
          "estimated_rows": null,
          "identifiers": [],
          "operator": "Optional(Expand)",
          "warnings": []
        }
      ],
      "details": "3 item(s)",
      "estimated_rows": null,
      "identifiers": [],
      "operator": "ProduceResults",
      "warnings": []
    },
... 48 more lines
```

</details>

**9. `explain_alert`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b"
}
```

The evidence object for community `71be0ffa095e…`: 5 members (A0000897, A0001287, A0001723, A0001818, A0005373), score 0.8436, rank 1 of 9.

- Shared identifiers: address AD0000896 shared by 5; device D0000896 shared by 5
- Money: in 82,073.13, out 27,959.08, between members 54,190.76, 21 cycles, 2026-10-20 to 2026-10-30
- Factors that fired: Money in and out of similar size within a day (5 accounts); New accounts sharing an identifier (5 accounts); Five or more accounts on one device (5 accounts)
- Score parts: cycles 1, formed_by_identifier 1, member_risk 0.951, new_accounts 1, shared_identifiers 1, speed 1
- The stored summary's source: `template`

<details><summary>The whole result</summary>

```
{
  "evidence": {
    "subject": "community",
    "key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b",
    "run_id": "run-20261202T060057Z-bed9ed",
    "member_count": 5,
    "member_keys": [
      "A0000897",
      "A0001287",
      "A0001723",
      "A0001818",
      "A0005373"
    ],
    "score": 0.8436,
    "score_parts": {
      "cycles": 1,
      "formed_by_identifier": 1,
      "member_risk": 0.951,
      "new_accounts": 1,
      "shared_identifiers": 1,
      "speed": 1
    },
    "shared_identifiers": [
      {
        "kind": "address",
        "key": "AD0000896",
        "members_sharing": 5
      },
      {
        "kind": "device",
        "key": "D0000896",
        "members_sharing": 5
      }
    ],
    "money": {
      "inflow": 82073.13,
      "outflow": 27959.08,
      "internal": 54190.76,
      "cycles": 21,
      "first_at": "2026-10-20T09:39:30Z",
      "last_at": "2026-10-30T21:51:25Z",
      "span_hours": 252.2
    },
    "factors": [
      {
        "factor_id": "in_and_out_within_a_day",
        "name": "Money in and out of similar size within a day",
        "accounts": 5,
        "evidence_ids": [
          "T0111289",
          "T0112857",
          "T0114420",
          "T0116122",
          "T0111184",
          "T0111277",
          "T0112731",
          "T0112747",
          "T0112837",
          "T0114388"
        ]
      },
      {
        "factor_id": "new_accounts_shared_identifier",
        "name": "New accounts sharing an identifier",
        "accounts": 5,
        "evidence_ids": [
          "D0000896",
          "AD0000896"
        ]
      },
      {
        "factor_id": "shared_device_5plus",
        "name": "Five or more accounts on one device",
        "accounts": 5,
        "evidence_ids": [
          "D0000896"
        ]
      }
    ],
    "top_members": [
... 38 more lines
```

</details>

**10. `describe_alert`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b",
  "text": "Five newly opened accounts share one address (AD0000896) and one device (D0000896). Between 20 and 30 October they took in 82,073.13, paid out 27,959.08 and moved 54,190.76 among themselves over 21 payment cycles, with money in and out of similar size within a day. The community scores 0.84, first of 9 in the slice. This could indicate accounts run together rather than by independent customers, with money moving in a loop between linked accounts. Rule out first a household or a shared computer, such as people sharing a home or office, before reading anything further into the flows."
}
```

**Not stored.** The lab kept the template instead: agent text failed checks: numbers: 20 is not in the evidence; 30 is not in the evidence.

The summary now on the community (source `template`):

> This community has 5 accounts and scores 0.84, ranking 1 of 9 communities in the slice; its members share address AD0000896 (5 members) and device D0000896 (5 members); they took in 82,073.13, paid out 27,959.08 and moved 54,190.76 between members; money went round 21 payment cycles among them; payments ran from 2026-10-20 to 2026-10-30; Money in and out of similar size within a day (5 accounts) and New accounts sharing an identifier (5 accounts) fired. A pattern like this could indicate accounts run together rather than by independent customers and money moving in a loop between linked accounts. An innocent explanation to rule out first is a household or a shared computer.

<details><summary>The whole result</summary>

```
{
  "stored": false,
  "summary": {
    "key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b",
    "text": "This community has 5 accounts and scores 0.84, ranking 1 of 9 communities in the slice; its members share address AD0000896 (5 members) and device D0000896 (5 members); they took in 82,073.13, paid out 27,959.08 and moved 54,190.76 between members; money went round 21 payment cycles among them; payments ran from 2026-10-20 to 2026-10-30; Money in and out of similar size within a day (5 accounts) and New accounts sharing an identifier (5 accounts) fired. A pattern like this could indicate accounts run together rather than by independent customers and money moving in a loop between linked accounts. An innocent explanation to rule out first is a household or a shared computer.",
    "source": "template",
    "model": null,
    "evidence_hash": "43d82493a9f02b857d4f1e0cae733576600ac870fdcf4c22b6ca8fa37aa44cda",
    "checks": {
      "numbers": false,
      "members": true,
      "verdict_words": true,
      "length": true,
      "parts": true
    },
    "failed_reason": "agent text failed checks: numbers: 20 is not in the evidence; 30 is not in the evidence"
  }
}
```

</details>

> The lab didn't store my text. It failed the numbers check because "20" and "30" (the dates) aren't in the evidence as numbers. I'll retry once without them.

**11. `describe_alert`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b",
  "text": "Five newly opened accounts share one address (AD0000896) and one device (D0000896). They took in 82,073.13, paid out 27,959.08 and moved 54,190.76 among themselves over 21 payment cycles, with money in and out of similar size within a day. The community scores 0.84, first of 9 in the slice. This could indicate accounts run together rather than by independent customers, with money moving in a loop between linked accounts. Rule out first a household or a shared computer, such as people sharing a home or office."
}
```

**Stored.** The agent's text passed every check.

The summary now on the community (source `agent`):

> Five newly opened accounts share one address (AD0000896) and one device (D0000896). They took in 82,073.13, paid out 27,959.08 and moved 54,190.76 among themselves over 21 payment cycles, with money in and out of similar size within a day. The community scores 0.84, first of 9 in the slice. This could indicate accounts run together rather than by independent customers, with money moving in a loop between linked accounts. Rule out first a household or a shared computer, such as people sharing a home or office.

<details><summary>The whole result</summary>

```
{
  "stored": true,
  "summary": {
    "key": "71be0ffa095edf1cbedb0e608683ce0be2a34f3b",
    "text": "Five newly opened accounts share one address (AD0000896) and one device (D0000896). They took in 82,073.13, paid out 27,959.08 and moved 54,190.76 among themselves over 21 payment cycles, with money in and out of similar size within a day. The community scores 0.84, first of 9 in the slice. This could indicate accounts run together rather than by independent customers, with money moving in a loop between linked accounts. Rule out first a household or a shared computer, such as people sharing a home or office.",
    "source": "agent",
    "model": null,
    "evidence_hash": "43d82493a9f02b857d4f1e0cae733576600ac870fdcf4c22b6ca8fa37aa44cda",
    "checks": {
      "numbers": true,
      "members": true,
      "verdict_words": true,
      "length": true,
      "parts": true
    },
    "failed_reason": null
  }
}
```

</details>

**12. `preview_push`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed"
}
```

The plan, from Relate's dry run:

| entity | kind | created | updated |
|---|---|---|---|
| Account | node | 0 | 103 |
| Alert | node | 21 | 0 |
| RiskCommunity | node | 9 | 0 |
| (Alert)-[:ALERT_ON]->(Account) | relationship | 21 | 0 |
| (Account)-[:IN_RISK_COMMUNITY]->(RiskCommunity) | relationship | 38 | 0 |

The lab's own delta against the master graph: 103 accounts scored, 21 new alerts, 9 new communities, 112 vectors, 0 reviewer decisions, about 268 KB.

<details><summary>The whole result</summary>

```
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "plan": [
    {
      "entity": "Account",
      "kind": "node",
      "total": 103,
      "created": 0,
      "updated": 103,
      "skipped": 0,
      "batches": 1,
      "landed": false,
      "error": null
    },
    {
      "entity": "Alert",
      "kind": "node",
      "total": 21,
      "created": 21,
      "updated": 0,
      "skipped": 0,
      "batches": 1,
      "landed": false,
      "error": null
    },
    {
      "entity": "RiskCommunity",
      "kind": "node",
      "total": 9,
      "created": 9,
      "updated": 0,
      "skipped": 0,
      "batches": 1,
      "landed": false,
      "error": null
    },
    {
      "entity": "(Alert)-[:ALERT_ON]->(Account)",
      "kind": "relationship",
      "total": 21,
      "created": 21,
      "updated": 0,
      "skipped": 0,
      "batches": 1,
      "landed": false,
      "error": null
    },
    {
      "entity": "(Account)-[:IN_RISK_COMMUNITY]->(RiskCommunity)",
      "kind": "relationship",
      "total": 38,
      "created": 38,
      "updated": 0,
      "skipped": 0,
      "batches": 1,
      "landed": false,
      "error": null
    }
  ],
  "plan_text": "entity                                           total  created  updated  skipped  warn  merge key      policy  batches\nAccount                                            103      103        0        0     0  account_id     add           1\nAlert                                               21       21        0        0     0  alert_key      add           1\nRiskCommunity                                        9        9        0        0     0  community_key  add           1\n(Alert)-[:ALERT_ON]->(Account)                      21       21        0        0     0                 add           1\n(Account)-[:IN_RISK_COMMUNITY]->(RiskCommunity)     38       38        0        0     0                 add           1\nAccount: UNWIND $rows AS row MERGE (n:`Account` {`account_id`: row.key.`account_id`}) SET n += row.props\nAlert: UNWIND $rows AS row MERGE (n:`Alert` {`alert_key`: row.key.`alert_key`}) SET n += row.props\nRiskCommunity: UNWIND $rows AS row MERGE (n:`RiskCommunity` {`community_key`: row.key.`community_key`}) SET n += row.props\n(Alert)-[:ALERT_ON]->(Account): UNWIND $rows AS row MATCH (a:`Alert` {`alert_key`: row.start.`alert_key`}) MATCH (b:`Account` {`account_id`: row.end.`account_id`}) MERGE (a)-[r:`ALERT_ON`]->(b) SET r += row.props\n(Account)-[:IN_RISK_COMMUNITY]->(RiskCommunity): UNWIND $rows AS row MATCH (a:`Account` {`account_id`: row.start.`account_id`}) MATCH (b:`RiskCommunity` {`community_key`: row.end.`community_key`}) MERGE (a)-[r:`IN_RISK_COMMUNITY`]->(b) SET r += row.props\ndry run: 5 entities, 192 rows planned; nothing was sent\n\n-- added by the lab, not printed by relate --\nThe created and updated columns of relate's table above assume the master graph is empty: its dry run does not read it, so it prints every row as created. The plan the review lists uses the lab's own counts instead, read from the master graph over Bolt, read only: Alert and RiskCommunity created are the delta's new keys, Account created is the staged accounts the master graph lacks, and a link is created unless it is already there. Total, batches and skipped are relate's.\nBefore any row is sent, the lab will create these uniqueness constraints on the master graph, over Bolt, IF NOT EXISTS: Alert.alert_key, RiskCommunity.community_key, LabRun.run_id. They are on the lab's own labels only; no customer label gets a constraint.\n",
  "delta": {
    "new_alerts": 21,
    "new_communities": 9,
    "accounts_scored": 103,
    "score_changes": {
      "new": 103,
      "0.0-0.1": 0,
      "0.1-0.2": 0,
      "0.2-0.5": 0,
      "0.5-1.0": 0
    },
    "missing_remote_keys": 0,
    "sampled": 103,
    "vectors": 112,
    "dispositions": 0,
    "bytes_estimate": 274856
  },
  "push_requested_at": null
}
```

</details>

> The plan writes only Account scores, Alert nodes, RiskCommunity nodes and their links, so I'm asking for the push.

**13. `apply_push`** on `lab`

```json
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "confirm": true
}
```

Waiting for a person: Nothing was sent. The push of run-20261202T060057Z-bed9ed waits for a person to confirm it: Review and push in the app (/review?run=run-20261202T060057Z-bed9ed), or `python -m lab push run-20261202T060057Z-bed9ed --confirm`.

<details><summary>The whole result</summary>

```
{
  "run_id": "run-20261202T060057Z-bed9ed",
  "pushed": false,
  "entities": [],
  "resumed": false,
  "waiting_for_person": true,
  "message": "Nothing was sent. The push of run-20261202T060057Z-bed9ed waits for a person to confirm it: Review and push in the app (/review?run=run-20261202T060057Z-bed9ed), or `python -m lab push run-20261202T060057Z-bed9ed --confirm`."
}
```

</details>

## The agent's report

> **Run:** run-20261202T060057Z-bed9ed
>
> - **Search:** 20 hits. The 1-hop slice around them is 372 nodes and 431 relationships, covering 103 accounts.
> - **Top community:** key `71be0ffa095edf1cbedb0e608683ce0be2a34f3b`, size 5, score 0.84, ranked 1 of 9.
> - **What its members share:** all five accounts (A0000897, A0001287, A0001723, A0001818, A0005373) use address AD0000896 and device D0000896.
> - **Evidence:** The members are new accounts on one device and address. They took in 82,073.13, paid out 27,959.08 and moved 54,190.76 among themselves over 21 payment cycles. This could indicate accounts run together rather than by independent customers, though a household or a shared computer should be ruled out first.
> - **Summary text:** My first `describe_alert` was replaced by the template. It failed the numbers check because "20" and "30" (the dates) aren't in the evidence as numbers. I resubmitted without the dates and the lab stored it (`source: agent`).
> - **Push:**
>   - The plan wrote only Account scores, Alert nodes, RiskCommunity nodes and their links, so I asked for the push.
>   - `apply_push` answered `pushed: false, waiting_for_person: true`. Nothing was sent.
>   - A person has to confirm it in the app's Review and push, or with `python -m lab push run-20261202T060057Z-bed9ed --confirm`.
> - **Failures:** None. The run's own summaries step used templates only because no `ANTHROPIC_API_KEY` is set.

## The same run in the app

The agent's run is an ordinary run: the app shows it like any other.

![The Run screen for the agent's run: nine of eleven steps done (this recipe skips the models step), pulled by Relate, the review on record, and the push not run.](img/agent-run.png)

*The Run screen for the agent's run: nine of eleven steps done (this recipe skips the models step), pulled by Relate, the review on record, and the push not run.*

![Results: the community the agent found, with the agent's own summary. Its first text failed the numbers check; this one passed.](img/agent-summary.png)

*Results: the community the agent found, with the agent's own summary. Its first text failed the numbers check; this one passed.*

![Review and push for the agent's run: what the push would do, and that the agent asked for it. Nothing is sent until a person confirms.](img/agent-asked.png)

*Review and push for the agent's run: what the push would do, and that the agent asked for it. Nothing is sent until a person confirms.*

## What the agent used, and what it could not do

The agent never saw a table of accounts. It searched the run's store by meaning and by words, read the
communities and the identifiers their members share with Cypher through Relate's server, and wrote its summary
from the evidence object the lab built from those links. Its report above is its own words, including anything
it could not do.

It stopped where its job stops. `apply_push` checked the confirm and the fresh review, recorded when the agent
asked, and sent nothing (decision 54). The manifest and the pictures above are from before anyone confirmed: every
step done except the push, which waits. Review and push shows a person the same dry run and delta the agent read,
and says when the agent asked.

The session ran against a fresh clone of this repo with its own bundled Neo4j, on Relate 1.1.0. The demo graph
was not touched.

The same agent with a different factor file is the next vertical: see
[Fraud today, other verticals next](../README.md#fraud-today-other-verticals-next).
