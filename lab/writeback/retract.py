"""Retract one run's writes from the master graph, over Bolt (page 01: "Push never deletes. Retractions go over Bolt").

`retract(run, spec, confirm=True)` undoes the run's writes and nothing else, in this order:

1. the run marker, first, so a run half taken back never looks whole;
2. each relationship between two customer labels whose `<prefix>run_id` is the run;
3. each own label's nodes whose `run_id` is the run, `DETACH DELETE`, which takes every relationship on them (the
   relationships touching an own node go with it);
4. each property target's `<prefix>*` properties, every one, from the nodes whose `<prefix>run_id` is the run.

It never deletes a customer's node or a customer's relationship, and leaves the constraints the push made on the
example's own labels. Refuses unless `confirm is True`, before it opens a connection. Deletes run in batches of
`LAB_PUSH_BATCH`. Afterwards the manifest's push is forgotten, so the run can be pushed again.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from lab.common.log import get_logger
from lab.common.neo4j import neo4j_session
from lab.contracts.manifest import StepStatus
from lab.roundtrip.queries import ident
from lab.settings import get_settings
from lab.writeback.common import WritebackRetractNotConfirmed, WritebackRun
from lab.writeback.spec import RUN_ID, WritebackSpec

log = get_logger("writeback.retract")


@dataclass
class RetractResult:
    run_id: str
    deleted: dict[str, int] = field(default_factory=dict)  # marker label, relationship entity or own label -> deleted
    cleaned: dict[str, int] = field(default_factory=dict)  # property target kind -> nodes its properties came off
    properties: dict[str, list[str]] = field(default_factory=dict)  # property target kind -> the names removed


def retract_statements(spec: WritebackSpec, batch: int) -> list[tuple[str, str]]:
    """The deletes, in order, as `(what, statement)`: each binds `$run`, deletes at most `batch` things and returns how
    many as `c`. The property targets' removals are built from the names found on the master graph."""
    b = max(1, int(batch))
    m = spec.marker
    out = [(m.label, f"MATCH (n:{ident(m.label)}) WHERE n.{ident(m.key)} = $run WITH n LIMIT {b} "
                     "DETACH DELETE n RETURN count(*) AS c")]
    own = spec.own_keys
    for rel in spec.relationships:
        if rel.start.label not in own and rel.end.label not in own:
            out.append((rel.entity, f"MATCH (:{ident(rel.start.label)})-[x:{ident(rel.type)}]->(:{ident(rel.end.label)}) "
                                    f"WHERE x.{ident(rel.run_property)} = $run WITH x LIMIT {b} "
                                    "DELETE x RETURN count(*) AS c"))
    for label in own:
        out.append((label, f"MATCH (n:{ident(label)}) WHERE n.{RUN_ID} = $run WITH n LIMIT {b} "
                           "DETACH DELETE n RETURN count(*) AS c"))
    return out


def _in_batches(session, statement: str, batch: int, run_id: str) -> int:
    """Run a statement that deletes at most `batch` things, until it deletes fewer."""
    total = 0
    while True:
        n = session.execute_write(lambda tx: tx.run(statement, run=run_id).single()["c"])
        total += n
        if n < max(1, batch):
            return total


def retract(run: WritebackRun, spec: WritebackSpec, confirm: bool = False) -> RetractResult:
    """Take one run's writes back off the master graph. Raises `WritebackRetractNotConfirmed` unless `confirm is True`;
    nothing is opened before that check."""
    if confirm is not True:
        raise WritebackRetractNotConfirmed(
            f"retract of {run.id} not confirmed: it deletes the run's {spec.marker.label}, its own nodes and "
            f"relationships and removes its properties. Nothing was touched.")
    settings = get_settings()
    batch = max(1, settings.push_batch)
    result = RetractResult(run.id)
    with neo4j_session(settings) as session:
        for what, statement in retract_statements(spec, batch):
            result.deleted[what] = result.deleted.get(what, 0) + _in_batches(session, statement, batch, run.id)
        for t in spec.targets:
            # found by `<prefix>run_id`, one of the properties removed, so each batch is final
            scope = f"MATCH (n:{ident(t.label)}) WHERE n.{ident(t.run_property)} = $run"
            keys = [r["k"] for r in session.run(f"{scope} RETURN n.{ident(t.key)} AS k", run=run.id)]
            names = sorted({r["n"] for r in session.run(
                f"{scope} UNWIND keys(n) AS n2 WITH DISTINCT n2 WHERE n2 STARTS WITH $prefix RETURN n2 AS n",
                run=run.id, prefix=t.prefix)})
            if keys and names:
                statement = (f"UNWIND $keys AS k MATCH (n:{ident(t.label)} {{{ident(t.key)}: k}}) REMOVE "
                             + ", ".join(f"n.{ident(x)}" for x in names))
                for i in range(0, len(keys), batch):
                    part = keys[i: i + batch]
                    session.execute_write(lambda tx, p=part, q=statement: tx.run(q, keys=p).consume())
            result.cleaned[t.kind], result.properties[t.kind] = len(keys), names

    manifest = run.manifest
    manifest.push = []
    manifest.routes.pop("push", None)
    relate = getattr(manifest, "relate", None)
    if isinstance(relate, dict):
        relate.pop("push", None)
    step = manifest.step("push")
    step.status, step.finished_at = StepStatus.PENDING, None
    step.note = "retracted: " + ", ".join(
        [f"{n} {what}" for what, n in result.deleted.items()]
        + [f"{t.prefix}* off {result.cleaned[t.kind]} {t.label}" for t in spec.targets])
    run.save()
    log.info("retracted %s: %s", run.id, step.note)
    return result


__all__ = ["RetractResult", "retract", "retract_statements"]
