"""The way out, the generic part (page 01, "Review" and "Push"; decisions 24 and 32): the relate calls, the ledger they
fold into, and the Bolt writes of the fallback. A pack gives them its labels, its shapes and its run marker; the fraud
example's `preview` and `apply` are in `lab.packs.fraud.roundtrip.push`.

`dry_run` runs `relate push --dry-run --json` over the labels a pack names and parses it with `lab.roundtrip.ledger`.
`relate_call` runs one real `relate push` of `--labels` or `--types`, folds its report into `manifest.push`, and says
`ok`, `failed` or `unreachable`; only `unreachable` (`unreachable_reason`) lets a pack fall back to Bolt, where
`bolt_nodes` and `bolt_rels` write the same keys with the same MERGE.

`relate push` reads the store, so the lab's writable connection to the push store is closed before every call
(`storage locked` otherwise) and reopens on next use. Nothing here opens a Bolt session of its own: the reads and
writes on the master graph take the caller's.
"""
from __future__ import annotations

from datetime import UTC, datetime

from lab.common.errors import NotConfirmed, UpstreamFailed
from lab.common.ids import iso_utc
from lab.common.relate_cli import RelateError, credentials_file, plaintext_flag, relate_cli
from lab.common.store import RunLike, rows
from lab.contracts.manifest import PushEntity, RunManifest, StepStatus
from lab.roundtrip import ledger
from lab.roundtrip.delta import read_remote
from lab.roundtrip.pull import unreachable_reason
from lab.roundtrip.queries import ident
from lab.roundtrip.stage import NodeShape, RelShape
from lab.settings import Settings


class PushError(UpstreamFailed):
    """Something stopped a review or a push before it could say anything more useful."""


class PushNotConfirmed(NotConfirmed):
    """`apply` was called without `confirm=True`. Nothing was touched."""


# ---- the master graph's own constraints (decision 32) ------------------------------------------------------------
UNIQUE_TYPES = ("UNIQUENESS", "NODE_PROPERTY_UNIQUENESS", "NODE_KEY")  # what SHOW CONSTRAINTS calls a node key, by version


def constraints_missing(session, own: tuple[tuple[str, str], ...]) -> list[tuple[str, str]]:
    """Which of the `(label, key)` uniqueness constraints in `own` the master graph lacks. A read. The type is checked
    here against `UNIQUE_TYPES`, every name Neo4j has given a node uniqueness constraint, not in the query."""
    have = {
        (r["labelsOrTypes"][0], r["properties"][0])
        for r in read_remote(
            session, "SHOW CONSTRAINTS YIELD type, entityType, labelsOrTypes, properties "
                     "WHERE entityType = 'NODE' RETURN type, labelsOrTypes, properties"
        )
        if r["type"] in UNIQUE_TYPES and len(r["labelsOrTypes"]) == 1 and len(r["properties"]) == 1
    }
    return [c for c in own if c not in have]


# ---- relate -----------------------------------------------------------------------------------------------------
def _args(run: RunLike, settings: Settings, creds, selector: list[str], *, dry_run: bool = False,
          as_json: bool = True) -> list[str]:
    args = ["push", "--to", str(creds), "--database", str(run.paths.push_store.resolve()), *selector,
            "--batch-size", str(settings.push_batch)]
    if dry_run:
        args.append("--dry-run")
    if as_json:
        args.append("--json")
    return [*args, *plaintext_flag(settings)]


def dry_run(run: RunLike, settings: Settings, labels: list[str], with_text: bool) -> tuple[list[PushEntity], str]:
    """`relate push --dry-run --json --labels LABELS` parsed, and (when asked) the same dry run as relate prints it.
    Never contacts the remote."""
    run.close()  # relate reads the push store; the lab's writer would lock it
    selector = ["--labels", ",".join(labels)]
    with credentials_file(settings) as creds:
        j = relate_cli(_args(run, settings, creds, selector, dry_run=True), check=False, settings=settings)
        t = (relate_cli(_args(run, settings, creds, selector, dry_run=True, as_json=False), check=False,
                        settings=settings) if with_text else None)
    for result in (j, t):
        if result is not None and result.returncode != 0:
            raise PushError(f"relate push --dry-run failed: {ledger.clean(result.error_line())}")
    report = j.json if isinstance(j.json, dict) else None
    if report is None:
        raise PushError("relate push --dry-run --json printed no report")
    return ledger.parse_report(report, batch_size=settings.push_batch), (t.stdout.strip() if t else "")


# ---- review -----------------------------------------------------------------------------------------------------
def settled(manifest: RunManifest, before: StepStatus) -> StepStatus:
    """The run's own status once a review has finished: what it was before the review, since a review is not a step of
    the run's work (a run left RUNNING makes `run_status` wait out its whole timeout). When that was PENDING or RUNNING,
    as older code left it after a review, or FAILED with no failed step left (an earlier review that has now passed),
    it is read from the steps: FAILED if any step failed, else DONE. Nothing else runs meanwhile: the review holds the
    run exclusively."""
    if before is StepStatus.DONE:
        return before
    return StepStatus.FAILED if any(s.status is StepStatus.FAILED for s in manifest.steps) else StepStatus.DONE


def waiting_since(manifest: RunManifest) -> str | None:
    """When an agent asked for the push, unless a push has landed since (both are `now_iso` strings, so they sort)."""
    asked, push = manifest.push_requested_at, manifest.step("push")
    if asked and push.status is StepStatus.DONE and push.finished_at and push.finished_at >= asked:
        return None
    return asked


def staged_pairs(conn, rel: RelShape) -> list[tuple]:
    """The `(start key, end key)` of every link of this type in the push store."""
    s, e = rel.start, rel.end
    found = rows(
        conn,
        f"MATCH (s:{ident(s.label)})-[:{ident(rel.type)}]->(e:{ident(e.label)}) "
        f"RETURN s.{ident(s.key)} AS s, e.{ident(e.key)} AS e",
    )
    return [(r["s"], r["e"]) for r in found]


# ---- push -------------------------------------------------------------------------------------------------------
def stopped_summary(entities: list[PushEntity]) -> str:
    """What landed and what did not, for the message of a push that stopped."""
    landed = [e.entity for e in entities if e.landed]
    waiting = [e.entity for e in entities if not e.landed]
    return (f"Landed: {', '.join(landed) or 'nothing'}. Not landed: {', '.join(waiting) or 'nothing'}. "
            "Apply again with confirm to resume.")


def _status(result, reported: list[PushEntity], kinds: tuple[str, ...], args: list[str]) -> tuple[str, str]:
    """`ok`, `failed` or `unreachable`, and why, for one relate push."""
    if result.returncode == 0:
        short = [e for e in reported if e.kind in kinds and e.entity != ledger.DANGLING and not e.landed]
        if short:
            return "failed", "relate skipped rows: " + "; ".join(e.error or e.entity for e in short)
        return "ok", ""
    reason = unreachable_reason(RelateError(args, result))
    if reason:
        return "unreachable", reason
    failure = ledger.parse_failure(result.error_line())
    return "failed", "relate push stopped: " + (failure.message if failure else f"exit {result.returncode}")


def relate_call(run: RunLike, settings: Settings, creds, flag: str, names: list[str],
                kinds: tuple[str, ...]) -> tuple[str, str]:
    """One `relate push` of `--labels` or `--types`, folded into the ledger. Returns `ok`, `failed` or `unreachable`,
    and why."""
    args = _args(run, settings, creds, [f"--{flag}", ",".join(names)])
    run.close()
    result = relate_cli(args, check=False, settings=settings)
    failure = ledger.parse_failure(result.error_line()) if result.returncode else None
    report = result.json if isinstance(result.json, dict) else None
    reported = ledger.parse_report(report, batch_size=settings.push_batch, returncode=result.returncode,
                                   failure=failure)
    run.manifest.push = ledger.merge(run.manifest.push, reported, kinds)
    run.save()
    return _status(result, reported, kinds, args)


def utc_iso(text: str | None) -> str | None:
    """An ISO-8601 time as the UTC `...Z` form the push store carries (decision 23); None for no time."""
    if not text:
        return None
    return iso_utc(datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC))


# ---- the Bolt fallback --------------------------------------------------------------------------------------------
def bolt_nodes(session, conn, shape: NodeShape, batch: int) -> PushEntity:
    """Every node of one label in the push store, MERGEd on its key in batches, read page by page by key."""
    label, key = ident(shape.label), ident(shape.key)
    statement = f"UNWIND $rows AS r MERGE (n:{label} {{{key}: r.key}}) SET n += r.props"
    total = created = batches = 0
    last = None
    while True:
        where = f"WHERE n.{key} > $last " if last is not None else ""
        page = rows(
            conn, f"MATCH (n:{label}) {where}RETURN n.{key} AS key, properties(n) AS props ORDER BY key LIMIT {int(batch)}",
            {"last": last} if last is not None else {},
        )
        if not page:
            break
        data = [{"key": r["key"], "props": {k: v for k, v in r["props"].items() if k != shape.key}} for r in page]
        summary = session.execute_write(lambda tx, d=data: tx.run(statement, rows=d).consume())
        created += summary.counters.nodes_created
        total, batches, last = total + len(data), batches + 1, page[-1]["key"]
        if len(page) < batch:
            break
    return PushEntity(entity=shape.label, kind="node", total=total, created=created, updated=total - created,
                      batches=batches, landed=True)


def bolt_rels(session, conn, rel: RelShape, batch: int) -> PushEntity:
    """Every link of one type in the push store, MERGEd between its keyed end nodes in batches."""
    s, e = rel.start, rel.end
    pairs = [{"s": a, "e": b} for a, b in staged_pairs(conn, rel)]
    statement = (
        f"UNWIND $rows AS r MATCH (a:{ident(s.label)} {{{ident(s.key)}: r.s}}) "
        f"MATCH (b:{ident(e.label)} {{{ident(e.key)}: r.e}}) MERGE (a)-[:{ident(rel.type)}]->(b)"
    )
    created = batches = 0
    for i in range(0, len(pairs), max(1, batch)):
        data = pairs[i : i + max(1, batch)]
        summary = session.execute_write(lambda tx, d=data: tx.run(statement, rows=d).consume())
        created += summary.counters.relationships_created
        batches += 1
    return PushEntity(entity=rel.entity, kind="relationship", total=len(pairs), created=created,
                      updated=len(pairs) - created, batches=batches, landed=True)


__all__ = ["UNIQUE_TYPES", "PushError", "PushNotConfirmed", "bolt_nodes", "bolt_rels", "constraints_missing", "dry_run",
           "relate_call", "settled", "staged_pairs", "stopped_summary", "utc_iso", "waiting_since"]
