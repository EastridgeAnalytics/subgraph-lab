"""The review a person reads before anything is sent (page 01, "Review"; decisions 32, 35, 37 and 60).

`preview(run, spec)` runs `relate push --dry-run --json` (and the text form) over the labels the push store holds
(`selector`), parses it with `lab.roundtrip.ledger.parse_report`, and then reads the master graph over Bolt, read only:

- every customer key in the push store the master graph lacks (`missing_customer_keys`). A keyed merge creates the
  nodes it sends, even in a push of relationships only, so one missing key stops the push (decisions 35 and 60);
- every key of the example's own nodes, and of its keyed relationships between customer nodes, that the master graph
  already holds under another run (`conflicts`). A push would take them over and a retract of either run could no
  longer put the graph back, so one stops the push too;
- which of the example's own uniqueness constraints the master graph lacks (`master_constraints_missing`): the push
  makes them, IF NOT EXISTS, and never one on a customer label (decision 32);
- the plan's created and updated columns, which relate's dry run cannot give because it does not read the master graph
  (it prints every row as created): a customer label's rows are updates, an own node or a relationship is created
  unless it is already there.

It records the `review` step, which a push needs newer than the last thing staged (decision 37), and writes nothing
anywhere else.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from lab.common.log import get_logger
from lab.common.neo4j import neo4j_session
from lab.common.store import rows
from lab.contracts.manifest import PushEntity
from lab.roundtrip import ledger
from lab.roundtrip.delta import missing_on_master, read_remote
from lab.roundtrip.push import dry_run as relate_dry_run
from lab.roundtrip.push import settled, waiting_since
from lab.roundtrip.queries import ident
from lab.settings import Settings, get_settings
from lab.writeback.common import NothingStaged, WritebackError, WritebackRun
from lab.writeback.spec import RUN_ID, WritebackSpec
from lab.writeback.stage import staged_counts

log = get_logger("writeback.review")

UNIQUE_TYPES = ("UNIQUENESS", "NODE_PROPERTY_UNIQUENESS", "NODE_KEY")  # what SHOW CONSTRAINTS calls a node key, by version


class Review(BaseModel):
    """What a person reads before a push."""

    run_id: str
    plan: list[PushEntity]  # relate's dry run, parsed, with created and updated counted on the master graph
    plan_text: str  # the dry run as relate printed it, and the lab's notes under it
    staged: dict[str, int]  # kind -> rows in the push store
    missing_on_master: dict[str, int]  # customer label -> keys in the push store the master graph lacks; any stops a push
    conflicts: dict[str, int] = Field(default_factory=dict)  # own label or relationship -> keys another run holds; any stops a push
    constraints_to_create: list[str] = Field(default_factory=list)  # "Label.key" the push will make on the master graph
    push_requested_at: str | None = None  # decision 54: when an agent asked for this push, while it is not done


def counts_of(run: WritebackRun, spec: WritebackSpec) -> dict[str, int]:
    """The staged counts, or `NothingStaged` when the push store holds nothing of the spec's kinds."""
    if not run.paths.push_store.exists():
        raise NothingStaged(f"nothing is staged for {run.id}: stage the {spec.name} results first")
    counts = staged_counts(run, spec)
    if not any(counts.values()):
        raise NothingStaged(f"nothing is staged for {run.id}: stage the {spec.name} results first")
    return counts


def selector(run: WritebackRun, spec: WritebackSpec) -> list[str]:
    """`--labels` for a full push: the spec's labels the push store holds, in the spec's order, never the run marker.
    Relate pushes the relationships between the labels it is given, so every end of every staged link is among them."""
    have = {r["l"] for r in rows(run.push_store(), "MATCH (n) UNWIND labels(n) AS l RETURN DISTINCT l")}
    return [label for label in spec.push_labels if label in have]


def dry_run(run: WritebackRun, spec: WritebackSpec, settings: Settings,
            with_text: bool) -> tuple[list[PushEntity], str]:
    """`relate push --dry-run --json` over the selector, parsed, and (when asked) as relate prints it. Never contacts
    the master graph."""
    labels = selector(run, spec)
    return relate_dry_run(run, settings, labels, with_text)


def staged_keys(run: WritebackRun, spec: WritebackSpec) -> dict[str, list]:
    """Every customer key in the push store, by label."""
    conn = run.push_store()
    return {label: [r["k"] for r in rows(conn, f"MATCH (n:{ident(label)}) RETURN n.{ident(key)} AS k ORDER BY k")]
            for label, key in spec.customer_keys.items()}


def missing_customer_keys(run: WritebackRun, spec: WritebackSpec, settings: Settings, session) -> dict[str, list]:
    """customer label -> the keys in the push store the master graph lacks. A read."""
    keys = staged_keys(run, spec)
    return {label: missing_on_master(session, label, spec.customer_keys[label], found, settings.key_batch)
            for label, found in keys.items() if found}


def _chunks(items: list, size: int):
    size = max(1, size)
    for i in range(0, len(items), size):
        yield items[i: i + size]


def master_state(run: WritebackRun, spec: WritebackSpec, settings: Settings, session
                 ) -> tuple[dict[str, int], dict[str, list]]:
    """What a push would create, per relate entity, and the keys another run already holds on the master graph, per
    own label or relationship. Read transactions only."""
    conn = run.push_store()
    created: dict[str, int] = {}
    conflicts: dict[str, list] = {}
    for label, key in spec.own_keys.items():
        keys = [r["k"] for r in rows(conn, f"MATCH (n:{ident(label)}) RETURN n.{ident(key)} AS k ORDER BY k")]
        there: dict = {}
        for part in _chunks(keys, settings.key_batch):
            there.update((r["k"], r["r"]) for r in read_remote(
                session, f"MATCH (n:{ident(label)}) WHERE n.{ident(key)} IN $keys "
                         f"RETURN n.{ident(key)} AS k, n.{RUN_ID} AS r", keys=part))
        created[label] = len(keys) - len(there)
        if taken := [k for k, r in there.items() if r != run.id]:
            conflicts[label] = taken
    for rel in spec.relationships:
        s, e = rel.start, rel.end
        pattern = f"(a:{ident(s.label)})-[x:{ident(rel.type)}]->(b:{ident(e.label)})"
        if rel.key:
            keys = [r["k"] for r in rows(conn, f"MATCH {pattern} RETURN x.{ident(rel.key)} AS k ORDER BY k")]
            there = {}
            run_prop = f"x.{ident(rel.run_property)}" if rel.run_property else "null"
            for part in _chunks(keys, settings.key_batch):
                there.update((r["k"], r["r"]) for r in read_remote(
                    session, f"MATCH ()-[x:{ident(rel.type)}]->() WHERE x.{ident(rel.key)} IN $keys "
                             f"RETURN x.{ident(rel.key)} AS k, {run_prop} AS r", keys=part))
            created[rel.entity] = created.get(rel.entity, 0) + len(keys) - len(there)
            if rel.run_property and (taken := [k for k, r in there.items() if r != run.id]):
                conflicts[rel.entity] = taken
        else:
            pairs = [{"s": r["s"], "e": r["e"]} for r in rows(
                conn, f"MATCH {pattern} RETURN a.{ident(s.key)} AS s, b.{ident(e.key)} AS e")]
            found = 0
            for part in _chunks(pairs, settings.key_batch):
                found += sum(r["n"] for r in read_remote(
                    session, f"UNWIND $rows AS r MATCH (a:{ident(s.label)} {{{ident(s.key)}: r.s}})"
                             f"-[:{ident(rel.type)}]->(b:{ident(e.label)} {{{ident(e.key)}: r.e}}) "
                             "WITH DISTINCT r.s AS s, r.e AS e RETURN count(*) AS n", rows=part))
            created[rel.entity] = created.get(rel.entity, 0) + len(pairs) - found
    return created, conflicts


def master_constraints_missing(session, spec: WritebackSpec) -> list[tuple[str, str]]:
    """Which of the spec's own uniqueness constraints (own labels and the run marker) the master graph lacks. A read."""
    have = {
        (r["labelsOrTypes"][0], r["properties"][0])
        for r in read_remote(
            session, "SHOW CONSTRAINTS YIELD type, entityType, labelsOrTypes, properties "
                     "WHERE entityType = 'NODE' AND type IN $types RETURN labelsOrTypes, properties",
            types=list(UNIQUE_TYPES))
        if len(r["labelsOrTypes"]) == 1 and len(r["properties"]) == 1
    }
    return [c for c in spec.master_constraints if c not in have]


def counted(plan: list[PushEntity], created: dict[str, int], missing: dict[str, list]) -> list[PushEntity]:
    """`plan` with `created` and `updated` from the master graph: a customer label's missing keys are its only creates
    (and stop the push), an own node or a relationship is created unless it is there."""
    made = {**created, **{label: len(keys) for label, keys in missing.items()}}
    out = []
    for e in plan:
        n = min(made.get(e.entity, 0), e.total)
        out.append(e.model_copy(update={"created": n, "updated": e.total - n}))
    return out


def notes(spec: WritebackSpec, to_create: list[tuple[str, str]], missing: dict[str, list],
          conflicts: dict[str, list]) -> list[str]:
    customers = ", ".join(spec.customer_keys) or "none"
    out = [
        "The created and updated columns of relate's table above assume the master graph is empty: its dry run does not "
        "read it, so it prints every row as created. The plan the review lists uses the lab's own counts instead, read "
        "from the master graph over Bolt, read only: a node of the example's own labels and a relationship are created "
        f"unless they are already there, and rows on the customer's labels ({customers}) are updates (a key the master "
        f"graph lacks stops the push). Total, batches and skipped are relate's. {spec.marker.label} is pushed on its "
        "own after everything else lands."]
    if to_create:
        out.append("Before any row is sent, the push will create these uniqueness constraints on the master graph, over "
                   f"Bolt, IF NOT EXISTS: {', '.join(f'{label}.{key}' for label, key in to_create)}. They are on the "
                   "example's own labels only; no customer label gets a constraint.")
    else:
        out.append("The master graph already has the uniqueness constraints on the example's own labels ("
                   + ", ".join(label for label, _ in spec.master_constraints) + ").")
    for label, keys in missing.items():
        if keys:
            out.append(f"STOP: {len(keys)} {label} keys in the push store are not on the master graph (for example "
                       f"{', '.join(map(str, keys[:5]))}). A keyed merge would create them as bare nodes, so the push is "
                       "refused. Nothing is sent.")
    for name, keys in conflicts.items():
        out.append(f"STOP: {len(keys)} {name} keys are already on the master graph under another run (for example "
                   f"{', '.join(map(str, keys[:5]))}). A push would take them over and no retract could put them back, "
                   "so the push is refused. Nothing is sent.")
    return out


def _read_master(run: WritebackRun, spec: WritebackSpec, settings: Settings, session):
    try:
        missing = missing_customer_keys(run, spec, settings, session)
        to_create = master_constraints_missing(session, spec)
        created, conflicts = master_state(run, spec, settings, session)
    except Exception as e:  # noqa: BLE001 (any failure to read means the checks did not pass)
        raise WritebackError(f"could not read the master graph over Bolt: {type(e).__name__}: {e}"[:400]) from e
    return missing, to_create, created, conflicts


def preview(run: WritebackRun, spec: WritebackSpec) -> Review:
    """The dry run and the master graph's side of it, as a person reads them. Raises `NothingStaged` (409) for an empty
    push store and `WritebackError` (502) when relate or the master graph cannot be read; writes only the manifest."""
    settings = get_settings()
    counts = counts_of(run, spec)
    manifest = run.manifest
    before = manifest.status  # a review is not the run's work: the status is put back below
    manifest.start("review")
    run.save()
    try:
        plan, text = dry_run(run, spec, settings, with_text=True)  # first: relate needs the push store to itself
        with neo4j_session(settings) as session:
            missing, to_create, created, conflicts = _read_master(run, spec, settings, session)
        plan = counted(plan, created, missing)
    except Exception as e:
        manifest.fail("review", f"{type(e).__name__}: {e}"[:500])
        run.save()
        raise
    finally:
        run.close()

    lines = notes(spec, to_create, missing, conflicts)
    if ledger.has_pending(manifest.push):
        landed = [e.entity for e in manifest.push if e.landed]
        waiting = [e.entity for e in manifest.push if not e.landed]
        lines.append(f"An earlier push of this run stopped. Landed: {', '.join(landed) or 'nothing'}. Not landed: "
                     f"{', '.join(waiting)}. Applying resumes it and pushes only what did not land.")
    plan_text = text + "\n\n-- added by the lab, not printed by relate --\n" + "\n".join(lines) + "\n"
    missing_counts = {label: len(missing.get(label, [])) for label in spec.customer_keys}
    manifest.finish("review", {"entities": len(plan), "rows": sum(e.total for e in plan),
                               "missing_on_master": sum(missing_counts.values()),
                               "conflicts": sum(len(k) for k in conflicts.values())})
    manifest.status = settled(manifest, before)
    run.save()
    return Review(run_id=run.id, plan=plan, plan_text=plan_text, staged=counts, missing_on_master=missing_counts,
                  conflicts={name: len(keys) for name, keys in conflicts.items()},
                  constraints_to_create=[f"{label}.{key}" for label, key in to_create],
                  push_requested_at=waiting_since(manifest))


__all__ = ["Review", "counted", "counts_of", "dry_run", "master_constraints_missing", "master_state",
           "missing_customer_keys", "notes", "preview", "selector", "staged_keys"]
