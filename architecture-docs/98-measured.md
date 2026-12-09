# 98 · Measured

Every number the other pages tagged "to measure", measured. Each row names its record in `measured/`, written by
`tools/measure.py`. A record names the runs it read, the machine, the command and the raw values. Run
`tests/acceptance/check_measured.py` to check that every number here is in the record its row names (A8).

**These are one laptop's numbers on synthetic data.** They say what the lab does on the seeds, on that laptop and
on one Aura Free instance. They say nothing about real fraud, real help desks, or a person reading the screens.

## The machine

| What | Value | Record |
|---|---|---|
| Operating system | Windows 11, build 26200, Docker Desktop | `20261116-run-seed-whole` |
| Processor | 12 logical CPUs, 10 cores, no GPU | `20261116-run-seed-whole` |
| Memory | 63.7 GB | `20261116-run-seed-whole` |
| Relate | 1.0.1 | `20261116-run-seed-whole` |

## Pull

From a Neo4j 2026.08.1 in Docker on the same machine, into a fresh Relate store. The seed is the bundled Neo4j's.
The 1M graph is the generator's other size (`--size 1m`), seeded into a second Neo4j for this and then removed.
Relate is `relate pull` through the Query API. Bolt is the lab's fallback, run on purpose. Peak memory is the
`relate` process for Relate, and the lab's own growth for Bolt.

| Pull | Nodes | Relationships | Time | Peak memory | Record |
|---|---|---|---|---|---|
| Seed, payments since 15 August, Relate | 39,293 | 90,605 | 15 s | 219 MB | `20261116-pull-seed-aug15-relate` |
| Seed, payments since 15 August, Bolt | 39,293 | 90,605 | 66 s | 382 MB | `20261116-pull-seed-aug15-bolt` |
| The whole seed, Relate | 39,481 | 149,937 | 28 s | 274 MB | `20261116-pull-seed-all-relate` |
| The whole seed, Bolt | 39,481 | 149,937 | 108 s | 435 MB | `20261116-pull-seed-all-bolt` |
| The 1M graph, Relate | 276,111 | 999,343 | 124 s | 1,677 MB | `20261116-pull-1m-relate` |
| The 1M graph, Bolt | 276,111 | 999,343 | 400 s | 2,155 MB | `20261116-pull-1m-bolt` |
| The fraud walk's slice from Aura Free (payments since 20 October), Relate | 28,677 | 30,882 | 13.3 s | Not measured | `20261207-aura-walk` |

- **Relate pulls three to four times faster than the Bolt fallback, at both sizes.** The fallback stays a fallback.
- From Aura the pull ran over the internet to a Free instance; it is one pull, not a comparison with the local rows.
- A pull takes the schema's labels and relationship types, so a few unlinked nodes the generator writes stay behind.

## Relate's memory

| What | The whole seed | The 1M graph | Record |
|---|---|---|---|
| `relate serve --read-only=live`, answering | 113 MB | 674 MB | `20261116-serve-seed-all`, `20261116-serve-1m` |
| The same after a two-hop count over every account | 115 MB | 678 MB | `20261116-serve-seed-all`, `20261116-serve-1m` |
| That two-hop count's time | 0.5 s | 7.3 s | `20261116-serve-seed-all`, `20261116-serve-1m` |
| The lab's estimate (page 07's sizes, the top of the range) | 118 MB | 797 MB | `20261116-pull-seed-all-relate`, `20261116-pull-1m-relate` |
| The store on disk after the pull | 10 MB | 140 MB | `20261116-pull-seed-all-relate`, `20261116-pull-1m-relate` |

- **Relate serving 1M relationships takes 674 MB**, inside the 0.6 to 0.8 GB page 07 expected. The lab's estimate
  errs high, as it is meant to.

## The first pass at 1M relationships

The first pass on the 1M graph's pulled store: Node2Vec from PyG's example on every node, then a template summary
on every account. Peak memory is the lab's growth while it ran: the graph, the training and the summaries.

| What | Value | Record |
|---|---|---|
| Nodes trained on, and accounts embedded | 276,111, and 69,781 | `20261116-firstpass-1m` |
| Time | 1,047 s | `20261116-firstpass-1m` |
| Peak memory | 2,224 MB | `20261116-firstpass-1m` |

- **The first pass needs more than page 07 guessed for PyG training.** It peaked at about 2.2 GB, against about
  0.5 GB. With Relate's 674 MB beside it, an 8 GB laptop still holds the 1M graph.
- At this size, a whole-store read of every payment in one statement passed Relate's 256 MB limit on a single
  value. Whole-store reads now page through the account keys (wave 6).

## The loop on the seed

Two runs on the seed, payments since 15 August. The search slice is the loop as the video shows it: 50 hits and
one account step. The whole pull scores every account in the store.

| Step | Search slice | Whole pull | Record |
|---|---|---|---|
| Pull | 11 s | 22 s | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| First pass, Node2Vec and summaries | 111 s | 129 s | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| The TGN example | 2.5 s | 939 s | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Scoring, communities and summaries | 31 s | 65 s | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Review: the dry run and the delta | 3.5 s | 9.1 s | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Push, 1,626 rows | 2.7 s | Not pushed | `20261116-run-seed-loop` |
| The whole run | 174 s | 1,178 s | `20261116-run-seed-loop`, `20261116-run-seed-whole` |

- **The TGN example is the slow step.** It trains on every account's payments. On a search slice it takes seconds.
  Since 9 December 2026 it skips itself over `LAB_TGN_MAX_ACCOUNTS` accounts ([TGN's size cap](#tgns-size-cap)).

## Scores against the planted truth

The generator plants mule rings, structuring and pass-through rings, and honest look-alikes: families on one laptop,
payroll accounts, landlords. A ring counts as held when at least three of its members are in the slice, enough to
form a community. "High" means a community at or above the alert threshold, 0.6.

| Measure | Search slice | Whole pull | Record |
|---|---|---|---|
| Accounts scored | 763 | 9,932 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Planted accounts among them | 78 | 366 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Alerts | 79 | 373 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Alert precision | 0.99 | 0.98 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Alert recall | 1.00 | 1.00 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Look-alike accounts that alerted | 0 of 71 | 4 of 1,168 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Rings held | 12 of 31 | 60 of 60 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Rings that came out whole | 11 of 12 | 60 of 60 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Mule rings whole and high | 4 of 4 | 20 of 20 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Structuring rings whole and high | 1 of 1 | 20 of 20 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Pass-through rings whole and high | 6 of 7 | 20 of 20 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| Look-alike groups in a high community | 0 of 32 | 1 of 60 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |
| High communities that hold planted accounts | 11 of 11 | 60 of 61 | `20261116-run-seed-loop`, `20261116-run-seed-whole` |

- **The one look-alike in a high community is a family of three on one laptop** that sends money back and forth
  within a day. It looks like a ring by every shape the lab measures. That is what the look-alikes are for.
- **Recall is partly by construction.** The generator plants the patterns the rules look for, so a perfect recall
  here says the rules find what they were written to find. It says nothing about real fraud.

## LPFormer on the seed

Measured on 9 December 2026 on the same Windows host, on the branch that added LPFormer (decision 91). Three runs of
the loop on the seed, payments since 15 August, with the loop's search: 50 hits and one account step, the same slice
in all three. The first is the loop as it ships, with TGN and LPFormer ticked. The second has LPFormer without TGN
and the third TGN without LPFormer. Other work ran on the machine, and the pull and the first pass took longer than on
16 November for a reason nobody found. So read the three columns against each other, not against the table above.

| What | TGN and LPFormer | LPFormer alone | TGN alone | Record |
|---|---|---|---|---|
| Accounts in the slice | 842 | 842 | 842 | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| Pull | 55 s | 42 s | 39 s | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| First pass, Node2Vec and summaries | 300 s | 310 s | 300 s | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| The model step | 60 s | 29 s | 12 s | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| Scoring, communities and summaries | 30 s | 25 s | 29 s | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| The whole run, to the review | 455 s | 416 s | 389 s | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| Alerts | 74 | 74 | 74 | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| Alert precision and recall | 0.99 and 1.00 | 0.99 and 1.00 | 0.99 and 1.00 | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| High communities, and those that hold planted accounts | 11 of 29, and 11 of 11 | 11 of 29, and 11 of 11 | 11 of 29, and 11 of 11 | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| Planted accounts in the slice | 73 | 73 | 73 | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone`, `20261209-run-seed-loop-no-lpformer` |
| Accounts LPFormer scored | 85 of 842 | 85 of 842 | Not run | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone` |
| Planted accounts among those it scored | 4 of 85 | 4 of 85 | Not run | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone` |
| Look-alike accounts among those it scored | 12 of 85 | 12 of 85 | Not run | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone` |
| Accounts it scored that alerted | 4 of 85 | 4 of 85 | Not run | `20261209-run-seed-loop-lpformer`, `20261209-run-seed-loop-lpformer-alone` |

- **LPFormer did not move the alerts.** The same accounts alerted with it and without it, and the same communities
  scored high. An account it scores rises by at most the factor's weight, and the supporting and unproven factors
  together stay under the alert threshold by arithmetic ([04](04-risk-scores.md)). Some community scores moved a
  little, and none crossed the threshold in these runs.
- **Its score did not pick out the planted accounts.** Of the accounts it scored, a smaller share are planted than in
  the slice as a whole. That is one seed and one slice, and why is not measured. The example scores pairs of accounts
  two hops apart that never paid each other. It is in the fraud example to show a recent PyG model running on a Neo4j
  subgraph and landing in the score.
- **Some summaries read differently.** The template names the two factors that fired on the most members, whatever
  their weight ([05](05-summaries.md)), so "Link prediction score" now appears in some summaries, in places ahead of a
  heavier rule.
- The search slice is larger here than on 16 November, and larger again in the image. The hits come from the first
  pass's vectors, which differ between the host and the image ([10](10-maps-and-gnns.md)). Why they moved since
  November is not measured.

LPFormer's time by slice size, timed by hand on the same host: the example's `run_model` on search slices of one
pulled store, each in a process that had already compiled PageRank. About two of the machine's logical CPUs were busy
with other work.

| Accounts in the slice | Nodes in the graph | Candidate pairs | Time | Accounts scored | Peak memory | Record |
|---|---|---|---|---|---|---|
| 204 | 816 | 1,673 | 2.5 s | 21 | 719 MB | `20261209-lpformer-sizes` |
| 521 | 2,074 | 6,019 | 8.3 s | 53 | 734 MB | `20261209-lpformer-sizes` |
| 842 | 3,321 | 13,497 | 22 s | 85 | 746 MB | `20261209-lpformer-sizes` |
| 979 | 3,849 | 16,522 | 25 s | 99 | 761 MB | `20261209-lpformer-sizes` |
| 1,506 | 5,936 | 34,840 | 46 s | 151 | 784 MB | `20261209-lpformer-sizes` |
| 2,047 | 8,004 | 61,914 | 89 s | 206 | 799 MB | `20261209-lpformer-sizes` |
| 2,945 | 11,552 | 133,156 | 217 s | 294 | 826 MB | `20261209-lpformer-sizes` |
| 4,078 | 16,041 | 243,874 | 357 s | 407 | 833 MB | `20261209-lpformer-sizes` |
| The first call in a process, on the 842 accounts | 3,321 | 13,497 | 36 s, of which PageRank 15 s | 85 | | `20261209-lpformer-sizes` |
| Its written scores, least to greatest | | | 0.993 to 1.000 | | | `20261209-lpformer-sizes` |

- **The time grows faster than the slice**, with the number of candidate pairs. That is why the example has a cap,
  `LAB_LPFORMER_MAX_ACCOUNTS` ([07](07-what-runs-where.md)). At the shipped cap a call took about a minute and a half
  on this laptop.
- Nearly all of the time is the training and the scoring of the pairs. The first call in a process also compiles
  PageRank, the row above.
- **Every written score is close to 1.** A row is written only for the top tenth of the accounts with a pair, so the
  factor acts as a flag ([04](04-risk-scores.md)).

In the image, through the server's API as the app calls it, with LPFormer ticked: the loop's search on a pull since
15 August, then the walk's slice (payments since 20 October, TGN unticked). Neither run was pushed.

| What | The search slice | The walk's slice | Record |
|---|---|---|---|
| Accounts scored | 871 | 7,254 | `20261209-lpformer-image` |
| The model step | 25 s | 0.15 s | `20261209-lpformer-image` |
| Accounts LPFormer scored | 86 | 0 | `20261209-lpformer-image` |
| Accounts TGN scored | 330 | Not run | `20261209-lpformer-image` |
| Pull, first pass, scoring | 24 s, 135 s, 19 s | 6.9 s, 86 s, 22 s | `20261209-lpformer-image` |
| From the request to the review | 209 s | 124 s | `20261209-lpformer-image` |
| Alerts | 69 | 211 | `20261209-lpformer-image` |
| Two threads in numba's parallel code at once, with the lock | 4 of 4 containers exited 0 | | `20261209-lpformer-image` |

- **Over its cap LPFormer skips itself and says so.** On the walk's slice the model step's note and the factor's
  reason are one sentence: "The lpformer model did not run: 7,254 accounts is more than its cap of 2,000." The walk's
  time does not change.
- **The lock holds on Linux.** In the image numba runs its `workqueue` threading layer, which aborts the process when
  two threads enter its parallel code at once. With `lab.common.NUMBA_LOCK` around LPFormer's PageRank and the map's
  UMAP, two threads at once finished every time. Without the lock the same probe aborted the process in CI's Linux
  image (decision 91).

## TGN's size cap

Measured on 9 December 2026 on the same Windows host, on the branch that gave TGN LPFormer's cap (decision 92). TGN's
time by slice size, timed by hand: the example's `run_model` on the same search slices of the same pulled store as
LPFormer's table above, one after another in one process. A call trains five epochs on one thread. Other work ran on
the machine, the most during the two largest slices, so those two were timed again in a second process.

| Accounts in the slice | Payments between them | Time | Accounts scored | Peak memory | Record |
|---|---|---|---|---|---|
| 204 | 292 | 0.6 s | 62 | 538 MB | `20261209-tgn-sizes` |
| 521 | 976 | 3.0 s | 179 | 562 MB | `20261209-tgn-sizes` |
| 842 | 1,958 | 6.9 s | 347 | 568 MB | `20261209-tgn-sizes` |
| 979 | 2,426 | 11 s | 427 | 574 MB | `20261209-tgn-sizes` |
| 1,506 | 4,541 | 24 s | 726 | 588 MB | `20261209-tgn-sizes` |
| 2,047 | 7,227 | 37 s | 1,046 | 600 MB | `20261209-tgn-sizes` |
| 2,945 | 12,725 | 107 s | 1,566 | 625 MB | `20261209-tgn-sizes` |
| 4,078 | 20,481 | 288 s | 2,331 | 646 MB | `20261209-tgn-sizes` |
| 2,945, timed again | 12,725 | 147 s | 1,566 | 595 MB | `20261209-tgn-sizes` |
| 4,078, timed again | 20,481 | 274 s | 2,331 | 641 MB | `20261209-tgn-sizes` |

- **At the shipped cap a call took well under a minute** on this laptop, less than half of LPFormer's time on the
  same slice. The cap is LPFormer's number, kept for both so the rule is one sentence (decision 92).
- **The time grows with the payments, and the payments grow faster than the accounts.** The whole seed is the far
  end of that: the model step's row in [the loop on the seed](#the-loop-on-the-seed).
- The two timings of the largest slices differ by more than a third on one of them. The machine was busy both
  times, so read these rows as an order of size.

In the image, with nothing unticked: the loop's search on a pull since 15 August, through the server's API and never
pushed, and the walk's slice through the app (the first of the two walks of that morning, under A1 below).

| What | The search slice | The walk's slice | Record |
|---|---|---|---|
| Accounts scored | 871 | 7,254 | `20261209-tgn-image` |
| The model step | 26 s | 0.59 s | `20261209-tgn-image` |
| Accounts TGN scored | 330 | 0 | `20261209-tgn-image` |
| Accounts LPFormer scored | 86 | 0 | `20261209-tgn-image` |
| Alerts | 69 | 211 | `20261209-tgn-image` |
| Communities | 30 | 172 | `20261209-tgn-image` |

- **Under the cap nothing changed.** The search slice gave the counts it gave before the cap, in the table under
  [LPFormer on the seed](#lpformer-on-the-seed).
- **Over the cap both models skip themselves, and the step says so in two sentences:** "The tgn model did not run:
  7,254 accounts is more than its cap of 2,000. The lpformer model did not run: 7,254 accounts is more than its cap of
  2,000." The `tgn` and `lpformer` factors are skipped with the same sentences as their reasons.

## The walk (A1)

From a clean clone with its own `.env`, `docker compose --profile local up`, then the app in a headless browser:
Connect, Models with TGN unticked, Slice by schema with payments since 20 October, Estimate, Run, then Review and
push and one confirm. `tests/acceptance/a1_walk.py` clicks and times it; the image was already built.

| Part | Time | Record |
|---|---|---|
| `docker compose up`: the seed made and loaded, Neo4j and the lab started | 49 s | `20261116-walk-subgraph-a1` |
| Connect, Models, Slice and the estimate | 1.5 s, 0.3 s, 4.3 s | `20261116-walk-subgraph-a1` |
| The run: pull, first pass, scoring, communities, summaries, review | 84 s | `20261116-walk-subgraph-a1` |
| Review and push, to "Pushed to the master graph" | 22 s | `20261116-walk-subgraph-a1` |
| From `compose up` to a reviewed push | 160 s | `20261116-walk-subgraph-a1` |
| Building the image first, on a machine that has never built it | 383 s | `20261116-image-subgraph-lab-dev-build` |

Again on 7 December 2026, from a clean clone of the `next-action` branch (both examples in the image, the fraud example
alone on), with its own project, ports and image tag. Its `up --build` rebuilt the image's dependency layer, because
the no-cache build before it left no cache to reuse, and the live test suites and the host-and-image probes ran on
the machine at the same time. The push wrote what the Aura walk's did: 14,579 rows, 7,325 created and 7,254 updated.

| Part | Time | Record |
|---|---|---|
| `docker compose up --build`, a rebuild of the dependency layer included | 786 s | `20261207-walk-sgl-na-k-judge` |
| Connect, Models, Slice and the estimate | 11 s, 0.8 s, 8.6 s | `20261207-walk-sgl-na-k-judge` |
| The run: pull, first pass, scoring, communities, summaries, review | 138 s | `20261207-walk-sgl-na-k-judge` |
| Review and push, to "Pushed to the master graph" | 33 s | `20261207-walk-sgl-na-k-judge` |
| The walk, `compose up` aside | 191 s | `20261207-walk-sgl-na-k-judge` |

Again on 9 December 2026, from a clean clone of the branch that added LPFormer (decision 91), with its own project,
ports and image tag. LPFormer stayed ticked and skipped itself over its cap, as the model step's note said, and the walk
unticked TGN as before. The image's layers came from the cache of a build earlier that night. The push wrote the same
rows as the 7 December walk's.

| Part | Time | Record |
|---|---|---|
| `docker compose up --build`, the layers from cache | 87 s | `20261209-walk-lpformer-j` |
| Connect, Models, Slice and the estimate | 13 s, 1.0 s, 8.7 s | `20261209-walk-lpformer-j` |
| The run: pull, first pass, scoring, communities, summaries, review | 118 s | `20261209-walk-lpformer-j` |
| Review and push, to "Pushed to the master graph" | 27 s | `20261209-walk-lpformer-j` |
| The walk, `compose up` aside | 168 s | `20261209-walk-lpformer-j` |

Twice more on the morning of 9 December 2026, from a clean clone of the branch that capped TGN (decision 92), each from
`compose up` under its own project, with the image's layers from cache. The first walk unticked nothing, as the README
now says: TGN and LPFormer both skipped themselves over their caps. The second unticked TGN, as every walk before it
did. Other work ran on the machine, more of it during the first walk. Every step took longer than the
night before, some several times as long, the steps the cap does not touch included. Both pushed the same rows as the
night's walk.

| Part | Nothing unticked | TGN unticked | Record |
|---|---|---|---|
| `docker compose up --build`, the layers from cache | 114 s | 106 s | `20261209-walk-tgncap-j`, `20261209-walk-tgncap-k` |
| Connect, Models, Slice and the estimate | 21 s, 1.5 s, 28 s | 16 s, 1.0 s, 14 s | `20261209-walk-tgncap-j`, `20261209-walk-tgncap-k` |
| The run: pull, first pass, scoring, communities, summaries, review | 306 s | 205 s | `20261209-walk-tgncap-j`, `20261209-walk-tgncap-k` |
| Of the run, the model step | 0.59 s | 0.23 s | `20261209-tgn-image` |
| Review and push, to "Pushed to the master graph" | 102 s | 42 s | `20261209-walk-tgncap-j`, `20261209-walk-tgncap-k` |
| The walk, `compose up` aside | 460 s | 279 s | `20261209-walk-tgncap-j`, `20261209-walk-tgncap-k` |
| Alerts, and communities | 211, and 172 | 211, and 172 | `20261209-tgn-image` |

- **A1 held on 16 November: under three minutes with the image built, and under ten with the first build.** On 7
  December, with both examples in the image and other work running on the machine, the walk took 191 s with the image
  built. The first build took 786 s in that run and 860 s with no cache, so a first run took about 16 to 18 minutes,
  over A1's 15. On 9 December, with LPFormer ticked and skipped, the walk took 168 s with the image built. Later that
  morning, on a busier machine, it took 460 s with nothing unticked and 279 s with TGN unticked. The model step was
  under a second in both, so the difference between the two is the machine's, and neither is under A1's three
  minutes. A run on a quiet machine is still to measure. A person reads each screen, so their time is longer.
  That is not measured yet.
- Until 9 December a run with TGN ticked added the TGN example's training on every account in the slice: the slow
  step above. Since then TGN skips itself over its cap ([TGN's size cap](#tgns-size-cap)), and it trains on a
  whole graph that size only when `LAB_TGN_MAX_ACCOUNTS` is raised.

## On Aura Free

Measured by the director on 7 December 2026 from the same Windows host, on an Aura Free instance (Neo4j 5.27-aura
Enterprise), with the branch at `0d7fa89` (the next-action run at `478d1fb`). The fraud walk is A1's script against the lab with `.env` pointing at Aura
(run `run-20261207T121508Z-d94558`). Aura Free's smaller published limit is 50,000 nodes and 175,000 relationships.

| What | Value | Record |
|---|---|---|
| A7: the demo bank loaded into an empty instance, then again | 2 passed, 10 deselected in 108.84 s; 139 s wall | `20261207-aura-a7` |
| The bank on Aura | 39,565 nodes and 150,000 relationships: Account 10,000, Address 9,851, Device 9,851, Email 9,863, TX 120,000, and 10,000 each of `HAS_ADDRESS`, `HAS_EMAIL`, `USES_DEVICE` | `20261207-aura-a7` |
| Next action, generated (seed 42, default size) | 5 s | `20261207-aura-nextaction` |
| Its loader with no option, beside the bank | Refused, 9 s; nothing written | `20261207-aura-nextaction` |
| Its loader with `--alongside fraud`, then again | 24 s, then 24 s with the counts unchanged | `20261207-aura-nextaction` |
| What the conversations add | 3,781 nodes, 10,573 relationships | `20261207-aura-nextaction` |
| Both examples in one database | 43,346 nodes, 160,573 relationships: under the smaller limit | `20261207-aura-nextaction` |
| The fraud walk: connect, models, slice | 7.7 s, 0.4 s, 18.4 s | `20261207-aura-walk` |
| The fraud walk: the run (pull, first pass, scoring, summaries, review) | 483.9 s, of which the first pass 170.1 s and the pull step 14.7 s | `20261207-aura-walk` |
| The fraud walk: review and push | 60.6 s; the push 14,579 rows in 6 entities, 7,325 created and 7,254 updated, 44.8 s | `20261207-aura-walk` |
| The fraud walk, end to end by script | 571.0 s | `20261207-aura-walk` |
| Retract by run id | 211 alerts, 172 communities and 1 `LabRun` removed, `risk_*` off 7,254 accounts, 14 s | `20261207-aura-walk` |
| Next action from Aura: the run, started through the screen's route | 420 s; the pull by Relate 23.9 s, 3,780 nodes and 10,573 relationships | `20261207-aura-nextactionrun` |
| Its steps: frames, embed, map, train, evaluate, recommend, review | 2 s, 43 s, 163 s, 165 s, 9 s, 3 s, 9 s | `20261207-aura-nextactionrun` |
| Its map and model | 11 clusters, 0 noise, 45 tree nodes (1, 11, 33); model `7b4d49db7fb105c5` | `20261207-aura-nextactionrun` |
| Its review, and a person's push | 11 entities, 4,567 rows, 0 missing on master, 0 conflicts; the push 66 s with its review printed, 4,568 rows in 12 entities | `20261207-aura-nextactionrun` |

- **A7 holds.** The demo bank loads into Aura Free, and a second load creates nothing.
- **Both examples fit Aura Free together**, under the smaller published limit.
- After the retract every label and relationship-type count was back to the seeds'.
- The run on Aura took 484 s where the local walk's took 84 s: the first pass alone took 170 s. Why is not measured.
- **Next action from Aura gives the host's map and model**: the same 45 tree nodes and model hash as the host walk,
  pulled through Relate from Aura into the host's lab (run `run-20261207T122656Z-be5b13`). A push without the JSON
  `true` answered 400. On Aura afterwards: one `HAS_MEMBER` per conversation, 140 conversations with an unbroken replay
  of 410 steps, 1,156 `RECOMMENDED`, one `NextActionRun`. Its map and train times are a loaded machine's. Its second
  push and its retract are not measured yet.

## The next-action example

Data seed 42 and training seed 42 at the `default` size (700 conversations), on Neo4j 2026.08.1, by the join's
builder on 6 December 2026. The host run is the walk on [09](09-next-best-action.md), from a clone on the Windows
host (run `run-20261207T002710Z-8222bc`). The image run is the judges' path from a clean clone, in the lab's Linux
image under Docker Desktop on the same host. The same seeds give another map and model inside the image than on the
host; [10](10-maps-and-gnns.md) says where they part.

| What | On the host | In the image | Record |
|---|---|---|---|
| The run, start to review | 370.1 s | 852.7 s | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| Pull by relate | 18.9 s: 3,780 nodes, 10,573 relationships | 51.4 s | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| Embed, map, train | 53.5 s, 56.9 s, 213.6 s | 230.8 s, 289.2 s, 238.7 s | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| The cluster tree: root, headline, finer; noise | 1, 11, 33; 0 | 1, 11, 37; 52 | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| The model hash | `7b4d49db7fb105c5` | `bb2bcde18dd6debe` | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| Test defeat: logged, lookup table, learned | 0.296, 0.032, 0.048 | 0.296, 0.032, 0.080 | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| What went back: `ReplayStep` for 140 conversations, `RECOMMENDED` | 410, 1,156 | 419, 1,156 | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |
| A person's push | 14.1 s, 4,568 rows in 12 entities | about 13 s, 4,612 rows in 12 entities | `20261207-walk-nextaction-host`, `20261207-walk-nextaction-image` |

On the host only: the review through the lab 2.8 s (4,567 rows, 11 entities); the agent's request 0.8 s, nothing
sent; the push again 11.2 s, nothing created; the retract 8.2 s. On the image only: `up --build` 1,166 s to the first
container, 917 s of it exporting and unpacking the image; `generate` and `seed` 20 s and 93 s; `next-action-seed`
124 s; `down -v` 20 s.

Proved again on 7 December 2026 from a clean clone of the finished branch, with its own project, ports and image
tag, the run started on the Next action screen and the push confirmed there:

| What | Value | Record |
|---|---|---|
| `up --build` with the override, a rebuild of the dependency layer included | 908 s | `20261207-walk-sgl-na-k-nextaction` |
| The seeds: `generate`, `seed`, `seed-schema`, `next-action-seed` | 8 s, 27 s, 18 s, 33 s | `20261207-walk-sgl-na-k-nextaction` |
| Start a run, to done | 259 s: pull by relate 11.8 s, embed 21.6 s, map 113.9 s, train 88.2 s, evaluate 7.7 s | `20261207-walk-sgl-na-k-nextaction` |
| The map and the model | 1, 11, 37 tree nodes and 52 noise; model `bb2bcde18dd6debe`: the join's image numbers again | `20261207-walk-sgl-na-k-nextaction` |
| Test defeat: logged, lookup table, learned | 0.296, 0.032, 0.080 | `20261207-walk-sgl-na-k-nextaction` |
| Push to the master graph, confirmed | 11.5 s from the click; 4,612 rows in 12 entities, 3,490 created, 1,122 updated | `20261207-walk-sgl-na-k-nextaction` |
| `down -v` | 16 s | `20261207-walk-sgl-na-k-nextaction` |

- **On this simulated data a lookup table matches the GNN.** The table's test defeat is lower than the learned
  policy's on both machines; [09](09-next-best-action.md) has the three training seeds and the intervals.
- **The same seeds give the same numbers on one machine, not across platforms.** The frames and the graph are the
  same; Node2Vec's vectors differ in the sixth decimal, UMAP makes that another layout, and the GNN's seeded initial
  weights differ in the eighth decimal. Page 10 has the steps.
- **At the test size the default cluster sizes can find no headline cluster.** With the 120 conversations of `small`
  and the default minimum of 30, the map found headline clusters on the Windows host and none on Linux (a container
  and the CI runner, 8 December): every conversation was headline noise, under seven finer groups. The default 700
  give headline clusters on both. The map tests set a minimum of 10, and 5 for the finer tier.

## The image

The `lab` image: CPU PyTorch, PyTorch Geometric, statsforecast, NetworkX, the Relate binary and the built app, on
Debian 13 with Python 3.12. On 16 November it carried Relate 1.0.1. On 7 December, on the `next-action` branch, it
carries Relate 1.1.0, both examples and the map libraries (scikit-learn, umap-learn and numba, decision 74); that build
ran with no cache in a clean clone, its own tag, while the default test suite ran beside it, and 596 s of it was
Docker Desktop exporting and unpacking the image.

| What | 16 November | 7 December, both examples | Record |
|---|---|---|---|
| Size, compressed (what a registry would send) | 1.01 GB | 1.18 GB | `20261116-image-subgraph-lab-dev`, `20261207-image-sgl-na-k-lab-judge-build` |
| Size, unpacked on disk | 4.66 GB | 5.34 GB | `20261116-image-subgraph-lab-dev`, `20261207-image-sgl-na-k-lab-judge-build` |
| Build from a clean clone with no cache | 383 s | 860 s | `20261116-image-subgraph-lab-dev-build`, `20261207-image-sgl-na-k-lab-judge-build` |
| Python distributions in the image, and those with a copyleft or unknown licence | 93, and 0 | 99, and 0 | `20261116-image-subgraph-lab-dev`, `20261207-image-sgl-na-k-lab-judge-build` |

- **No GPL in the image.** `tools/check_licenses.py` reads every distribution's licence from its metadata, inside
  the image. The Debian base carries the usual GNU tools, as every Debian image does; nothing of the lab links them.
  The bundled Neo4j is Neo4j's own Community image, pulled as it is and not part of this one.

## Not measured yet

| What | Why | Record |
|---|---|---|
| The next-action example's second push and retract on Aura | The run stays on Aura for a look in Bloom | |
| Why the next-action map and model differ between the host and the image | Where they part is found, on the maps page; why the rounding differs is not | |
| Pull from Aura at 1M relationships | Both of Aura Free's published limits are below it; it needs a larger instance | |
| Cost per summary through the Anthropic API | Waiting for a key; every summary so far came from the template | |
| How long a person takes to go from `docker compose up` to a reviewed push | The walk above is a script's clicks | |
| The walk with nothing unticked, on a quiet machine | Both walks made after TGN took its cap ran on a busy laptop | |
| LPFormer on a quiet machine, and its time by slice size in the image | The rows above are one busy laptop's, on the host | |
| Why LPFormer's score did not pick out the planted accounts | One seed and one slice; nobody has looked at which pairs it ranks first | |
