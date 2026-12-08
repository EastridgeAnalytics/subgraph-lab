# Relate 1.6.0 against the lab

8 December 2026. Relate 1.6.0 came out today, so a judge who installs Relate now gets 1.6.0. The lab moves its pin
from 1.1.0 to 1.6.0 (decisions 49 and 89) on this check. The CLI came from the release page, its SHA-256 matching
`SHA256SUMS` (`relate-windows-amd64.exe` 1c0d6603…, `relate-linux-amd64` b4c5e088…). The library is
`relate-db==1.6.0` from PyPI; the lock file changed for it alone. Every call ran with `DO_NOT_TRACK=1`. The release
notes for 1.2.0 to 1.6.0 were read against the lab first.

**Verdict.** The lab runs on 1.6.0 with four fixes. Relate's refusal of a commit over its cap now says "256 MB", and
the loader only knew "64". Relate words an unreachable Query API differently, and the Bolt fallback only knew the old
words. `relate push` now carries a zoned datetime, which the live tests used to make a batch fail. And the library now
releases Python's GIL while a store closes, which opened a race in the lab's worker that the GIL used to hide; a claim
now waits for the close (decision 90). Each fix has a test that fails without it. Everything ran green: the unit
suites on Windows and Linux, the slow loader test, the live suites, the app, the image, both walks from a clean clone,
and Relate's MCP server stays read-only. The Linux suite, the image, the two walks from a clean clone and the next-action and write-back live suites ran
before decision 90; the Windows suite, the payments live suite, acceptance and the walk on Aura ran with it.

| Claim | Where | Result on 1.6.0 |
|---|---|---|
| `relate pull` copies whatever the Cypher returns over the Query API v2 | 01 | Holds. 34 nodes, 50 relationships and 4 constraints from the test Neo4j, with the same summary line the lab parses. The A1 walk pulled 28,677 nodes, 30,882 relationships and 4 constraints from the bundled Neo4j by `relate pull` in 22.3 s |
| The destination must be empty | 01 | Holds, same message: "destination database is not empty; pull writes into an empty database only" |
| A Query API that cannot be reached sends the pull or push to Bolt | 01 | **The wording changed.** 1.1.0 said "HTTP request to URL failed". 1.6.0 says "NEO4J_URI reached no Query API origin (tried URL (io: …))" when nothing answers, and "Query API request to URL failed (io: …)" for a DNS or TLS failure. The lab read none of these as unreachable, so the fallback would not have run: five of the payments suite's live tests failed before the fix. Fixed; the four new lines, verbatim, are in the unit test |
| `relate push` merges on keys, never deletes, a dry run first | 01 | Holds. The live tests push, fail on purpose, resume, and push the same run twice; the second push changes nothing (A3). The `--json` report and the failure line read as the ledger expects |
| Push carries every property type | 01 | **Changed.** A zoned datetime now pushes, and lands in Neo4j as a `ZONED DATETIME` (a new live test holds Relate to it). The live tests that used it to make a batch fail now use a UUID, which the test Neo4j refuses: "DataUnsupportedByStoreFormat … storing properties of type UUID is not supported in aligned store format". Decision 23 stands: the push store carries UTC strings |
| `relate serve --read-only=live` follows another writer | 00, 07 | Holds. The unit test that starts a real server sees the lab's write and refuses a write of its own. In the walk's lab it served the run's store, and its MCP server read 7,254 accounts there |
| Relate's MCP server offers `get_schema` and `read_cypher`, read-only | 06 | Holds. On the walk's lab, `tools/list` on the MCP port gives `read_cypher` and `get_schema`, both marked read-only. A `CREATE` through `read_cypher` is refused ("Only MATCH queries are allowed for read-query"), `write_cypher` is an unknown tool, and the store holds nothing new. 1.6.0's change to `write_cypher` does not reach the lab |
| One commit cannot exceed the cap | 01, 07 | **Changed.** The cap is 256 MB by default from 1.3.0 (`RELATE_WAL_PAYLOAD_LIMIT` sets it, in bytes). 150,000 rows of about 63 MB now commit; 700,000 rows are refused with `DataError`, and the text says "256 MB" where 1.1.0 said "64 MiB". The loader recognised the refusal by "64", so a batch over the cap would have failed instead of halving. The loader now knows it by its wording, and its slow test sends about 290 MB |
| Vector and full-text indexes, hybrid `SEARCH` in one statement | 02 | Holds. The unit tests on the fixture store, and the four queries on `demo/README.md`. An embedding written as a list stays a `LIST<FLOAT>` at full precision through a checkpoint, so 1.6.0's default of FLOAT16 for an untyped vector does not touch it |
| The committed demo store | demo | Opens on 1.6.0 read-only, and every command on `demo/README.md` returns its quoted output but one line: `relate serve` prints another `hint:` line, now on the page. The file's SHA-256 and `git status` are the same after every documented command. Opened for writing, 1.6.0 migrates the file: format version 5 to 9, 9,785,344 to 19,496,960 bytes, the same answers, and Relate 1.1.0 can no longer open it ("unsupported snapshot version 9"). So the page's queries stay `--read-only` |
| Errors on the command line | all | 1.6.0 still ends an error with a `hint:` line, now worded by the feedback grant ("agent feedback is not enabled …"). The lab reads the `Error:` line |
| The lab's API answers while the worker closes a run | 06 | **Changed, and fixed (decision 90).** The manifest says a step is done before the worker has closed the run and let it go. `relate-db` 1.6.0 releases Python's GIL while a store closes (1.5.0's notes); 1.1.0 held it: a second thread ran once during a 3.1 s close on 1.1.0, and 1,422 times during a 2.2 s close on 1.6.0. The API and the worker share one process, so on 1.1.0 a request that came in during the close waited for it, and on 1.6.0 it is answered at once and refused: "run X is running; wait for it to reach its review". The payments suite's agent loop over MCP polls every 50 ms and asks for `preview_push` the moment `score` is done. It failed on 1.6.0 each of the four times it ran, and passed twice on 1.1.0 in the same code. A5, which polls once a second, passed in the suite and alone, and failed once while the machine was loaded. The fix keeps the worker's order: a claim that arrives while the worker closes a run whose steps are over waits for the close, up to `CLOSE_WAIT` (30 s), as it did on 1.1.0; a run that is mid-step is still refused at once. `test_a_claim_waits_while_the_worker_closes_a_run_whose_steps_are_over` in `tests/fraud/test_api.py` holds a real close open and fails on `RunBusy` without the change. With it the agent's loop passed three times in a row on 1.6.0, and in the whole suite |
| The image's binary | 07 | The 1.6.0 Linux binary asks for glibc 2.35 at most (its symbol versions) and runs on Debian 12's 2.36, where 1.0.1 and 1.1.0 needed 2.39 (the Dockerfile's note). The image stays on Debian 13 |
| Aura | 01, 07 | Holds. The fraud walk ran against one Aura Free instance (Neo4j 5.27) on 8 December, on 1.6.0 with decision 90. `relate pull` copied 28,677 nodes, 30,882 relationships and 20 constraints in 20.4 s; from a Neo4j 5 source 1.6.0 now copies the uniqueness constraints, and the run went through with them in its store. `relate push` wrote 14,579 rows in 6 entities, 7,325 created and 7,254 updated, the same as on 1.1.0 on 7 December ([98](../98-measured.md)). The retract by run id removed 211 alerts, 172 communities and the `LabRun`, and took `risk_*` off 7,254 accounts. Afterwards every label and relationship count, every account property name, the 20 constraints and the 22 indexes were what they were before the walk: 43,346 nodes and 160,573 relationships. The walk took 211 s by script and is not on 98 |

## The tests on 1.6.0

| What | Result |
|---|---|
| Unit tests, `uv run pytest -q`, Windows | 1071 passed, 2 skipped, 57 deselected, in 543 s, with decision 90 (1070 passed before it) |
| The same on Linux (Debian 13, Python 3.12, four CPUs) | 1070 passed, 2 skipped, 57 deselected, in 550 s; `uv sync`, the installer, `ruff` and `check_docs.py` clean |
| The loader's slow test, a real refused commit | Passes in 13 s. Without the fix it fails on 1.6.0's `DataError` |
| Live tests against the test Neo4j (the payments suite) | 35 passed with decision 90 (34 passed and the agent's MCP loop failed before it). The generator's live test was not run: it starts containers of its own |
| The next-action pack's live tests | 14 passed |
| The write-back engine's live module | 3 passed |
| The app: `npm ci`, `npm run typecheck`, `npm test` | Clean; 16 files, 332 tests passed |
| The image | Builds on Debian 13. Inside it `relate --version` prints 1.6.0, `relate-db` is 1.6.0, and the licence check reads 99 distributions with nothing to look at |
| A1, the fraud walk from a clean clone | Reached "Pushed" (14,579 rows in 6 entities by relate, `LabRun` last): compose up 194.6 s, connect 24.6, models 1.6, slice 15.3, run 170.6, review and push 36.0. In Neo4j: the run's `LabRun`, 211 `Alert`, 172 `RiskCommunity`, 211 `ALERT_ON`, 6,730 `IN_RISK_COMMUNITY`, 7,254 scored accounts. Not recorded with `--record` |
| The next-action walk from the same clone | Started the way the Next action screen does. The run pulled 3,780 nodes, 10,573 relationships and 20 constraints by `relate pull` in 10.1 s and was done in 257.6 s; the push with a person's confirm took 8.9 s. In Neo4j: 49 `MapCluster`, 419 `ReplayStep`, 1,156 `RECOMMENDED`, 700 `HAS_MEMBER` and one `NextActionRun`. The retract took them all away and left the bank whole (10,000 `Account`, 120,000 `TX`) |

## What 1.6.0 changes that the lab does not use

`relate query --classify`, `relate import` and its graph types, store config in `relate.yaml`, statement timeouts
(`serve` now stops a statement at 30 seconds by default; the lab's reads through it are short), packed vector
storage, shortest paths that honour relationship predicates, the Java and Android clients, and MCP's `write_cypher`
returning rows (the lab serves read-only, so the tool is not offered). Pulls from a Neo4j 5.x source now copy
uniqueness constraints; Neo4j 2026.08.1 gave its constraints to `relate pull` on 1.1.0 already. None of these is
measured here, and 98's numbers were taken on 1.0.1 and 1.1.0.

## Worth reporting upstream

Nothing the lab found is broken in Relate. Three changes cost the lab a fix each, and none is marked as
breaking: the cap's new size and text (1.3.0), the wording of an unreachable Query API (not in the notes), and the
library's release of the GIL in `close()` (1.5.0), which is right but changes timing for anyone who shares a process
between a writer and a server. The zoned-datetime push failure from wave 0 is fixed (1.5.0).
