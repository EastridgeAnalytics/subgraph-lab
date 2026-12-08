"""The push, after a person confirms (page 01, "Push"; decisions 24, 32, 35, 37, 50, 54 and 60).

`apply(run, spec, confirm)` refuses unless `confirm is True`, as its first act, before anything is opened. Then: nothing
staged is a 409; a push needs a review newer than the last thing staged (decision 37); the dry run runs again (every
push follows one); rows relate would skip, a customer key the master graph lacks, or a key of the example's own that
another run holds stop the push before anything is sent; the spec's own uniqueness constraints are made on the master
graph, IF NOT EXISTS, over Bolt, and nothing on a customer label (decision 32); `relate push --labels` over the
selector; then the run marker, written into the push store and sent by its own `relate push`, last (decision 28).

A push that stops records what landed (`lab.roundtrip.ledger`) and the next `apply` resumes: the labels and types that
did not land, the marker last. Only when the Query API cannot be reached (`lab.roundtrip.pull.unreachable_reason`) does
the same write go over Bolt, the same keys and the same MERGE, recorded on the manifest with its reason.

`request(run, spec, confirm)` is an agent's door (decision 54): with `LAB_PERSON_CONFIRMS` on, the default, it records
`push_requested_at` on the manifest and sends nothing; a person confirms. With the setting off it is `apply`.
"""
from __future__ import annotations

from typing import Any

from lab.common.ids import canonical_json, iso_utc
from lab.common.log import get_logger
from lab.common.neo4j import neo4j_session
from lab.common.relate_cli import credentials_file
from lab.common.store import rows
from lab.contracts.api import PushResult
from lab.contracts.manifest import PushEntity, Route, StepStatus, now_iso
from lab.roundtrip import ledger
from lab.roundtrip.indexes import unique_constraint
from lab.roundtrip.push import bolt_nodes, relate_call, stopped_summary
from lab.roundtrip.queries import ident
from lab.settings import Settings, get_settings
from lab.writeback.common import WritebackError, WritebackNotConfirmed, WritebackRun, require_fresh_review
from lab.writeback.review import (
    counts_of,
    dry_run,
    master_constraints_missing,
    master_state,
    missing_customer_keys,
    selector,
)
from lab.writeback.spec import Relationship, WritebackSpec
from lab.writeback.stage import ensure_push_constraints

log = get_logger("writeback.push")


def _refuse(run: WritebackRun, what: str) -> WritebackNotConfirmed:
    return WritebackNotConfirmed(f"push of {run.id} not confirmed: {what} needs confirm=True after a person has seen the "
                                 "review. Nothing was sent.")


# ---- request (decision 54) -----------------------------------------------------------------------------------------
def request(run: WritebackRun, spec: WritebackSpec, confirm: bool = False) -> PushResult:
    """An agent asks for the push. With LAB_PERSON_CONFIRMS on it records the ask and sends nothing."""
    if confirm is not True:
        raise _refuse(run, "the request")
    if not get_settings().person_confirms:
        return apply(run, spec, True)
    try:
        counts_of(run, spec)
    finally:
        run.close()
    require_fresh_review(run)
    run.manifest.push_requested_at = now_iso()
    run.save()
    how = f": {spec.confirm_hint.format(run_id=run.id)}" if spec.confirm_hint else "."
    return PushResult(run_id=run.id, pushed=False, waiting_for_person=True, entities=[],
                      message=f"Nothing was sent. The push of {run.id} waits for a person to confirm it{how}")


# ---- the master graph's own constraints (decision 32) ------------------------------------------------------------
def ensure_master_constraints(spec: WritebackSpec, settings: Settings | None = None) -> list[tuple[str, str]]:
    """Create the spec's own constraints (own labels, the run marker) on the master graph where missing, IF NOT EXISTS.
    Returns the ones it created. Never a constraint on a customer label: it loops over `spec.master_constraints`."""
    try:
        with neo4j_session(settings) as session:
            missing = master_constraints_missing(session, spec)
            for label, key in missing:
                session.run(unique_constraint(label, key)).consume()
            return missing
    except Exception as e:
        raise WritebackError(f"could not make the {spec.name} constraints on the master graph over Bolt: "
                             f"{type(e).__name__}: {e}"[:400]) from e


# ---- push ----------------------------------------------------------------------------------------------------------
def apply(run: WritebackRun, spec: WritebackSpec, confirm: bool = False) -> PushResult:
    """Push the run's push store to the master graph: the only function here that writes there, besides `retract`.

    Raises `WritebackNotConfirmed` unless `confirm is True` (nothing else has run by then), `NothingStaged` for an empty
    push store and `ReviewNeeded` without a fresh review. Anything that goes wrong after that comes back as
    `PushResult(pushed=False, message=...)`, with what landed on the manifest for a resume."""
    if confirm is not True:
        raise _refuse(run, "apply")
    settings = get_settings()
    counts = counts_of(run, spec)
    require_fresh_review(run)
    manifest = run.manifest
    resumed = ledger.has_pending(manifest.push)
    manifest.start("push")
    run.save()
    try:
        ok, message = _apply(run, spec, settings, counts, resumed)
    except Exception as e:
        log.exception("push of %s failed", run.id)
        ok, message = False, f"{type(e).__name__}: {e}"[:500]
    finally:
        run.close()
    if not ok:
        manifest.fail("push", message[:500])
        run.save()
        return PushResult(run_id=run.id, pushed=False, entities=list(manifest.push), resumed=resumed,
                          message=f"Push stopped: {message} {stopped_summary(manifest.push)}".strip())
    route = manifest.routes.get("push", Route.RELATE)
    sent = sum(e.total for e in manifest.push)
    manifest.finish("push", {"entities": len(manifest.push), "rows": sent,
                             "created": sum(e.created for e in manifest.push),
                             "updated": sum(e.updated for e in manifest.push), "resumed": int(resumed)},
                    note=f"route {route.value}")
    manifest.status, manifest.finished_at = StepStatus.DONE, now_iso()
    relate = getattr(manifest, "relate", None)
    if isinstance(relate, dict):  # decision 64: a manifest that says what Relate did at each step
        labels = ",".join(e.entity for e in manifest.push if e.kind == "node" and e.entity != spec.marker.label)
        relate["push"] = (f"relate push --labels {labels} from the push store, then {spec.marker.label} as its own "
                          "push" if route is Route.RELATE else
                          "the Query API could not be reached; the same rows went over Bolt (see fallbacks)")
    run.save()
    what = "Resumed and finished the push" if resumed else "Pushed"
    return PushResult(run_id=run.id, pushed=True, entities=list(manifest.push), resumed=resumed,
                      message=f"{what}: {sent} rows in {len(manifest.push)} entities by {route.value}; "
                              f"{spec.marker.label} {run.id} written last.")


def _stop_reasons(run: WritebackRun, spec: WritebackSpec, settings: Settings) -> str | None:
    """Why nothing may be sent: customer keys the master graph lacks, keys another run holds. Read over Bolt."""
    try:
        with neo4j_session(settings) as session:
            missing = {label: keys for label, keys in missing_customer_keys(run, spec, settings, session).items() if keys}
            _, conflicts = master_state(run, spec, settings, session)
    except Exception as e:  # noqa: BLE001 (a check that cannot read has not passed)
        return f"could not check the push store's keys on the master graph over Bolt: {type(e).__name__}: {e}"[:400]
    reasons = []
    if missing:
        what = "; ".join(f"{len(keys)} {label} keys (for example {', '.join(map(str, keys[:5]))})"
                         for label, keys in missing.items())
        reasons.append(f"{what} in the push store are not on the master graph; a keyed merge would create them as bare "
                       "nodes, so nothing was sent (decisions 35 and 60).")
    if conflicts:
        what = "; ".join(f"{len(keys)} {name} keys (for example {', '.join(map(str, keys[:5]))})"
                         for name, keys in conflicts.items())
        reasons.append(f"{what} are already on the master graph under another run; a push would take them over, so "
                       "nothing was sent.")
    return " ".join(reasons) or None


def _apply(run: WritebackRun, spec: WritebackSpec, settings: Settings, counts: dict[str, int],
           resumed: bool) -> tuple[bool, str]:
    manifest = run.manifest
    marker = spec.marker.label
    plan, _ = dry_run(run, spec, settings, with_text=False)  # every push follows a dry run, even one nobody asked for
    if bad := ledger.blockers(plan):
        return False, "the dry run shows rows the push would skip, so nothing was sent: " + "; ".join(bad) + "."
    if why := _stop_reasons(run, spec, settings):
        return False, why
    manifest.push = ledger.reconcile(manifest.push, plan, marker) if resumed else ledger.fresh(plan, marker)
    if not resumed or "push" not in manifest.routes:
        manifest.routes["push"] = Route.RELATE  # a fallback below says otherwise; a resume keeps an earlier fallback
    run.save()

    created = ensure_master_constraints(spec, settings)
    if created:
        log.info("created the %s constraints on the master graph: %s", spec.name, created)
    ok, message, bolt = _push_entities(run, spec, settings)
    if not ok:
        return False, message
    return _push_marker(run, spec, settings, counts, bolt)


def _push_entities(run: WritebackRun, spec: WritebackSpec, settings: Settings) -> tuple[bool, str, bool]:
    """Everything but the marker: one push of every label when nothing has landed, else only what did not. Returns
    whether it worked, why not, and whether the Bolt fallback carried it."""
    manifest = run.manifest
    marker = spec.marker.label
    calls: list[tuple[str, list[str], tuple[str, ...]]] = []
    if ledger.nothing_landed(manifest.push, marker):
        calls.append(("labels", selector(run, spec), ("node", "relationship")))
    else:
        if labels := ledger.pending_labels(manifest.push, marker):
            calls.append(("labels", labels, ("node",)))
        if types := list(dict.fromkeys(ledger.pending_types(manifest.push))):
            calls.append(("types", types, ("relationship",)))
    with credentials_file(settings) as creds:
        for flag, names, kinds in calls:
            status, text = relate_call(run, settings, creds, flag, names, kinds)
            if status == "unreachable":
                ok, message = _bolt_push(run, spec, settings, text)
                return ok, message, True
            if status == "failed":
                return False, text, False
    return True, "", False


# ---- the run marker, last ------------------------------------------------------------------------------------------
def _encoded(value: Any) -> Any:
    """A map, or a list that is not all floats, as JSON; anything else as it is."""
    if isinstance(value, dict):
        return canonical_json(value)
    if isinstance(value, list | tuple):
        if value and all(isinstance(v, float) for v in value):
            return list(value)
        return canonical_json(list(value))
    return value


def marker_props(run: WritebackRun, spec: WritebackSpec, counts: dict[str, int], route: Route) -> dict[str, Any]:
    """The marker's properties without its key and `finished_at`. A value that is None is left out."""
    props = {name: _encoded(v) for name, v in spec.marker.properties.items() if v is not None}
    props["route_push"] = route.value
    props["counts"] = canonical_json(counts)
    return props


def _write_marker(run: WritebackRun, spec: WritebackSpec, counts: dict[str, int], route: Route) -> dict[str, Any]:
    """Put the marker in the push store and close the store so relate can read it. A push of the same, unchanged run
    keeps the `finished_at` of the first, so pushing twice changes nothing."""
    m = spec.marker
    conn = run.push_store()
    ensure_push_constraints(conn, spec)
    props = marker_props(run, spec, counts, route)
    found = rows(conn, f"MATCH (n:{ident(m.label)} {{{ident(m.key)}: $id}}) RETURN properties(n) AS p", {"id": run.id})
    old = found[0]["p"] if found else {}
    same = bool(found) and {k: v for k, v in old.items() if k not in ("finished_at", m.key)} == props
    props["finished_at"] = old["finished_at"] if same and "finished_at" in old else iso_utc()
    if stale := [k for k in old if k not in props and k != m.key]:
        conn.execute(f"MATCH (n:{ident(m.label)} {{{ident(m.key)}: $id}}) REMOVE "
                     + ", ".join(f"n.{ident(k)}" for k in stale), {"id": run.id})
    conn.execute(f"MERGE (n:{ident(m.label)} {{{ident(m.key)}: $id}}) SET n += $props", {"id": run.id, "props": props})
    run.close()
    return props


def _push_marker(run: WritebackRun, spec: WritebackSpec, settings: Settings, counts: dict[str, int],
                 bolt: bool) -> tuple[bool, str]:
    """The marker is its own push, after everything else; over Bolt when this push already fell back to it."""
    manifest = run.manifest
    m = spec.marker
    route = Route.BOLT if bolt else Route.RELATE
    props = _write_marker(run, spec, counts, manifest.routes.get("push", route))
    if route is Route.RELATE:
        with credentials_file(settings) as creds:
            status, text = relate_call(run, settings, creds, "labels", [m.label], ("node",))
        if status == "failed":
            return False, text
        if status == "unreachable":
            manifest.fallback("push", Route.BOLT, text)
            run.save()
            route = Route.BOLT
            props = _write_marker(run, spec, counts, Route.BOLT)
    if route is Route.BOLT:
        statement = f"MERGE (n:{ident(m.label)} {{{ident(m.key)}: $id}}) SET n += $props"
        try:
            with neo4j_session(settings) as session:
                session.execute_write(lambda tx: tx.run(statement, id=run.id, props=props).consume())
        except Exception as e:
            manifest.push = ledger.merge(
                manifest.push, [ledger.marker_entity(m.label, error=f"{type(e).__name__}: {e}"[:300])], ("node",))
            return False, f"{m.label} did not reach the master graph over Bolt: {type(e).__name__}: {e}"[:300]
        manifest.push = ledger.merge(manifest.push, [ledger.marker_entity(m.label, landed=True)], ("node",))
    run.save()
    return True, ""


# ---- the Bolt fallback ---------------------------------------------------------------------------------------------
def bolt_relationship(session, conn, rel: Relationship, batch: int) -> PushEntity:
    """Every link of one relationship kind in the push store, MERGEd between its keyed ends on the master graph over
    Bolt, on its key when it has one, with its properties."""
    s, e = rel.start, rel.end
    found = rows(conn, f"MATCH (a:{ident(s.label)})-[x:{ident(rel.type)}]->(b:{ident(e.label)}) "
                       f"RETURN a.{ident(s.key)} AS s, b.{ident(e.key)} AS e, properties(x) AS p ORDER BY s, e")
    data = [{"s": r["s"], "e": r["e"], "key": r["p"].get(rel.key) if rel.key else None, "props": r["p"]} for r in found]
    merge = (f"MERGE (a)-[x:{ident(rel.type)} {{{ident(rel.key)}: r.key}}]->(b)" if rel.key
             else f"MERGE (a)-[x:{ident(rel.type)}]->(b)")
    statement = (f"UNWIND $rows AS r MATCH (a:{ident(s.label)} {{{ident(s.key)}: r.s}}) "
                 f"MATCH (b:{ident(e.label)} {{{ident(e.key)}: r.e}}) {merge} SET x += r.props")
    created = batches = 0
    for i in range(0, len(data), max(1, batch)):
        part = data[i: i + max(1, batch)]
        summary = session.execute_write(lambda tx, d=part: tx.run(statement, rows=d).consume())
        created += summary.counters.relationships_created
        batches += 1
    return PushEntity(entity=rel.entity, kind="relationship", total=len(data), created=created,
                      updated=len(data) - created, batches=batches, landed=True)


def _bolt_push(run: WritebackRun, spec: WritebackSpec, settings: Settings, reason: str) -> tuple[bool, str]:
    """The Query API cannot be reached: write what has not landed over Bolt, nodes first, the same keys and MERGE."""
    manifest = run.manifest
    manifest.fallback("push", Route.BOLT, reason)
    run.save()
    log.warning("falling back to Bolt writes: %s", reason)
    pending = {e.entity for e in manifest.push if not e.landed}
    conn = run.push_store()
    current = ""
    try:
        with neo4j_session(settings) as session:
            for label in spec.push_labels:
                if label in pending:
                    current = label
                    manifest.push = ledger.merge(
                        manifest.push, [bolt_nodes(session, conn, spec.node_shape(label), settings.push_batch)], ("node",))
                    run.save()
            for rel in spec.relationships:
                if rel.entity in pending:
                    current = rel.entity
                    manifest.push = ledger.merge(
                        manifest.push, [bolt_relationship(session, conn, rel, settings.push_batch)], ("relationship",))
                    run.save()
    except Exception as e:
        message = f"Bolt fallback stopped at {current}: {type(e).__name__}: {e}"[:400]
        log.warning(message)
        return False, message
    finally:
        run.close()
    return True, ""


__all__ = ["apply", "bolt_relationship", "ensure_master_constraints", "marker_props", "request"]
