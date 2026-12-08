# 01 · The round trip

A subgraph goes from Aura into Relate, gets enriched, and comes back as a keyed merge after a dry run. The trip is the
same for any graph. The labels and counts on this page are the fraud example's; the next-action example takes the same
trip through the write-back engine (below). Every Relate
behaviour on this page was run against Relate 1.0.1 in wave 0 ([review](reviews/wave-0-relate-1.0.1.md)) and
again on 1.1.0 ([review](reviews/relate-1.1.0.md)) and on 1.6.0 ([review](reviews/relate-1.6.0.md)) unless it says
"to measure".

```mermaid
sequenceDiagram
  participant A as Aura
  participant L as The lab
  participant R as Run store
  participant S as Push store
  participant P as A person
  L->>A: relate pull --query, over the HTTP Query API
  A-->>R: the nodes, relationships and paths the query returned
  L->>R: create the vector and full-text indexes
  L->>R: slice, score, summarise
  L->>S: stage keys and risk_* under a run id
  L->>L: relate push --dry-run
  L->>A: sample remote keys for the delta
  L->>P: the plan plus the delta
  P-->>L: confirm
  L->>A: relate push from the push store, keyed merge, batches of 5,000
  L->>A: LabRun, its own push, last
```

## Pull

`relate pull --query Q --database PATH` copies whatever the Cypher returns, nodes, relationships or paths, into a
Relate store over Neo4j's HTTP Query API v2. The uniqueness constraints on the pulled labels come with it.

- **The destination must be empty, so every run gets a fresh run store.**
- **The lab creates the vector and full-text indexes after every pull.**
- One checkpoint, after the last statement.
- Relate reads `NEO4J_URI` as an `http(s)` Query API address. The lab passes it `NEO4J_QUERY_URI`, derived from
  the Bolt `NEO4J_URI` when unset, and adds `--allow-plaintext` only for an `http://` address.
- A schema pull takes the payments in the window (`since` inclusive, `until` exclusive) and the identifier links of
  the accounts that paid in it.
- A failed pull removes the run store, so the run can pull again.
- Relate documents no batching or timings. The lab measured pulls at the seed's size and at 1M relationships, by
  both routes: [98](98-measured.md).
- The fallback is parallel Bolt reads over disjoint account-key ranges. It runs when the Query API cannot be
  reached (refused, DNS, timeout, TLS, a 5xx, or a 404 that is not a Neo4j error), never on a 401, a Cypher error
  or a missing database. The route taken and the reason are recorded on the run. A Cypher-mode fallback uses one
  reader and needs relationships returned with their end nodes.

## Stage

Results come back from a model or a rule as one table with a key column. The lab writes that table into a
**push store**: a second Relate store per run that holds only keys, `risk_*` properties, `Alert`,
`RiskCommunity` and `LabRun` nodes, and their links, with a uniqueness constraint per label.

- **One format in: a table with a key column.**
- **The pulled store is never pushed.** It would re-send every pulled property, and payments between the same two
  accounts would merge into one.
- **Timestamps in the push store are UTC ISO-8601 strings.** `relate push` fails on zoned datetimes, on 1.0.1 and on 1.1.0.
  1.6.0 pushes them (Relate fixed it in 1.5.0), and the rule stands (decision 89).
- One commit cannot exceed Relate's cap: 64 MiB on 1.0.1 and 1.1.0, 256 MB by default on 1.6.0. The loader starts
  at 20,000 rows, raises until refused, and backs off by half.
- Alert keys are `sha1(run_id | account_id | window)`. Community keys are `sha1(run_id | lowest member key)`.
- The library is `relate-db` on PyPI, pinned at 1.6.0 with the CLI (decisions 49 and 89).

## Review

`relate push --dry-run --json` prints the plan without contacting Aura. The plan is not a diff against Aura, so the
lab adds one: it samples the remote for keys that are missing or changed, and shows new alerts and communities,
scores that moved grouped by size, vectors, and bytes to send.

- **A person sees the plan and the delta before anything is sent.**
- **The plan's created and updated columns are the lab's own counts.** The dry run does not read the master graph:
  it prints every row as created, and prints the same after the push has landed (run against the test Neo4j in
  wave 5c; not yet on Aura). The review counts them over Bolt, read only: `Alert` and `RiskCommunity` created are the
  delta's new keys, an account is created only if the master graph lacks it, and a link is created unless it is
  already there. Total, batches and skipped are relate's. The review's text says which is which.
- **One confirm, a person's. The confirmed push is the only code path in the lab that writes to the master graph.**
  It is `apply(run, confirm=True)`, reached from the app's Review and push, from
  `python -m lab push RUN_ID --confirm`, and from the `apply_push` tool only when `LAB_PERSON_CONFIRMS` is off. By
  default the tool asks for the push and sends nothing (decision 54). The seed loaders outside it only fill an empty
  database (decision 52), or, opt-in, one holding the other example's seed (decision 84, waiting on the owner).

## Push

`relate push --to CREDS --database PUSH_STORE` merges on keys in batches of 5,000 by default. Keys come from the
push store's uniqueness constraints. A keyed merge creates nodes that do not exist yet, which is how `Alert` and
`RiskCommunity` nodes and their links reach Aura. A label with no key is skipped and reported, never guessed.

- **Push never deletes. Retractions, when a run needs them, go over Bolt.**
- **Push never creates a customer node.** Every account key in the push store is checked on the master graph first;
  one missing key stops the whole push (decision 35).
- Push stops at the first failing batch and names the batch, the row range and the statement. `relate push` has no
  resume flag, so the manifest records which entities landed and a resume pushes the rest. A resent batch is
  harmless: the merge is keyed.
- Pushing the same run twice changes nothing the second time.
- `LabRun` is its own push, after everything else lands, with counts, the model hash and the factor file version.
  If it is there, the run landed whole.
- Reviewer decisions travel with the push as `risk_disposition`, with who and when.
- The Bolt fallback writes scores in batches of 5,000 to 10,000 and vectors in batches of 1,000 to 2,000.

## The write-back engine

`lab/writeback/` is the same trip for any example, driven by a spec the example builds (decision 80): property targets
(`<prefix>*` on existing nodes, stamped with the run), its own nodes and relationships, and a run marker pushed last.
From the spec the engine derives the push store's constraints, the `--labels`, the master graph's constraints (the
example's own labels only), the customer keys checked before a push, the plan's counts, the Bolt fallback and the
retract by run id. A key another run holds stops a push, as a missing customer key does. The next-action example
writes back through it ([09](09-next-best-action.md), "What goes back"); the fraud example keeps its own
`lab/packs/fraud/roundtrip/`, as above.

## The same Cypher on both sides

A slice query, a pattern check or an as-of filter written against the Relate store runs on Aura unchanged. Relate
holds the working copy so that stays true.

## Known gaps

Pull and push were run against a local Neo4j 2026.08.1 in wave 0, and against one Aura Free instance on 7 December
2026: the fraud walk's pull, push and retract, and A7 ([98](98-measured.md)). The fraud walk ran there again on
Relate 1.6.0 on 8 December, with the same push and a clean retract ([review](reviews/relate-1.6.0.md)). Not yet
at 1M relationships from Aura.

## Where it lives

`lab/roundtrip/`: the generic mechanics, with public names a pack builds on. The pull into a fresh store and its Bolt
readers and writer, the loader, the checks on a staged table, the dry run and the ledger with the run marker as an
argument, the push and its Bolt writes, and the delta's reads. `lab/packs/fraud/roundtrip/`: the payments example on
top of them, its pull statements and search indexes, its three staged kinds, its review, delta and push with `LabRun`
last, and its retract. `lab/writeback/`: the write-back engine an example drives with a spec; the round trip's generic
mechanics underneath it. `lab/common/errors.py`: the error bases the routes and tools answer with one status each.
