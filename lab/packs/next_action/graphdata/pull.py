"""The way in for a pack run: the conversation graph from Neo4j into the run's fresh Relate store (page 09, "Relate at
each step"; page 01, "Pull").

`relate pull --query` takes the statements below as one `;`-separated list, every one returning graph elements. Wave 0
ran this against a throwaway Neo4j 2026.08.1 with Relate 1.1.0: every pack label and type came across, with the uniqueness
constraints on the keys (the review file names the commands). The store must be empty, so every run gets a fresh one.

The fallback, as for the lab's own pull, is Bolt, only when the Query API cannot be reached
(`lab.roundtrip.pull.unreachable_reason` decides), recorded on the manifest with its reason. The core's Bolt readers and
writer (`lab.roundtrip.pull.Writer` and `run_jobs`) take the keyed labels as an argument, so the pack reuses them with
`KEYED`.

The data track owns this file.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from lab.common.log import get_logger
from lab.common.neo4j import neo4j_driver
from lab.common.relate_cli import RelateError, credentials_file, plaintext_flag, relate_cli
from lab.common.store import open_store
from lab.contracts.manifest import Route
from lab.packs.next_action.contracts.graph import NODES, RELS
from lab.roundtrip.indexes import unique_constraint
from lab.roundtrip.pull import (
    PullCounts,
    PullError,
    Writer,
    parse_summary,
    require_empty,
    reset_store,
    run_jobs,
    unreachable_reason,
)
from lab.settings import get_settings

if TYPE_CHECKING:
    from lab.packs.next_action.run import NextActionRun

log = get_logger("packs.next_action.pull")

KEY_OF = {n.label: n.key for n in NODES}
KEYED: dict[str, str] = dict(KEY_OF)  # label -> key, for the Bolt fallback's joins


def pull_statements() -> list[str]:
    """One statement per relationship type in `RELS`, each `RETURN a, r, b`, plus one per label so that a node with no
    relationship (an article nobody was offered) still comes across. Measured in wave 0 on a toy graph; at size, to measure."""
    out = [f"MATCH (a:{r.start})-[x:{r.type}]->(b:{r.end}) RETURN a, x, b" for r in RELS]
    out += [f"MATCH (n:{n.label}) RETURN n" for n in NODES]
    return out


PULL_QUERY = ";\n".join(pull_statements())


@dataclass
class NextActionPullResult:
    route: str  # "relate", "bolt" or "frames"
    nodes: int
    relationships: int
    constraints: int
    seconds: float
    reason: str | None = None  # why a fallback ran


def pull(run: NextActionRun) -> NextActionPullResult:
    """Fill `run.paths.store` from the master graph with `relate pull --query PULL_QUERY`, or with `build_store` when the
    run's spec says `source: frames`. Records the route on the manifest (`routes["pull"]` and `relate["pull"]`), the
    counts on the `pull` step, and any fallback with its reason. Refuses a store that is not empty.

    A run from frames has no `routes["pull"]` (a route is Relate or Bolt) and says `frames` on `relate["pull"]`. A failed
    pull leaves no store, so the run can try again.
    """
    require_empty(run)  # a store that holds nodes is refused before anything is touched
    manifest = run.manifest
    manifest.start("pull")
    manifest.routes.pop("pull", None)
    run.save()
    run.close()  # `relate pull` is the store's one writer while it runs
    reason: str | None = None
    try:
        if run.spec.source == "frames":
            route, (counts, seconds) = "frames", _from_frames(run)
        else:
            route, counts, reason, seconds = _from_neo4j(run)
    except Exception as e:
        manifest.fail("pull", f"{type(e).__name__}: {e}"[:500])
        run.save()
        reset_store(run)
        raise
    if run.spec.frames_dir and (Path(run.spec.frames_dir) / "generator.json").is_file():
        from lab.packs.next_action.contracts.frames import META_FILE, GeneratorMeta

        meta = GeneratorMeta.model_validate_json((Path(run.spec.frames_dir) / META_FILE).read_text(encoding="utf-8"))
        manifest.seed_fingerprint = meta.fingerprint
    if route == "relate":
        manifest.routes["pull"] = Route.RELATE
        manifest.relate["pull"] = (f"relate pull --query: {len(NODES)} labels and {len(RELS)} relationship types in "
                                   f"{len(pull_statements())} statements, into a fresh run store, {seconds:.1f} s")
    elif route == "bolt":  # `manifest.fallback` set routes["pull"] and the fallback's reason before the Bolt read began
        manifest.relate["pull"] = f"no: the Query API could not be reached ({reason}); the same statements ran over Bolt"
    else:
        manifest.relate["pull"] = (f"no: source is frames, so the run store was built from {run.spec.frames_dir} without "
                                   "Relate's pull or a Neo4j")
    manifest.finish("pull", {"nodes": counts.nodes, "relationships": counts.relationships,
                             "constraints": counts.constraints}, note=f"route {route}, {seconds:.1f}s")
    run.save()
    log.info("pulled %d nodes and %d relationships by %s in %.1fs", counts.nodes, counts.relationships, route, seconds)
    return NextActionPullResult(route=route, nodes=counts.nodes, relationships=counts.relationships,
                         constraints=counts.constraints, seconds=seconds, reason=reason)


def _from_frames(run: NextActionRun) -> tuple[PullCounts, float]:
    from lab.packs.next_action.graphdata.store import build_store

    if not run.spec.frames_dir:
        raise PullError("a run from frames needs frames_dir")
    started = time.perf_counter()
    written = build_store(Path(run.spec.frames_dir), run.paths.store)
    return (PullCounts(nodes=written["nodes"], relationships=written["relationships"], constraints=len(NODES)),
            time.perf_counter() - started)


def _from_neo4j(run: NextActionRun) -> tuple[str, PullCounts, str | None, float]:
    settings = get_settings()
    started = time.perf_counter()
    try:
        counts = _relate_pull(run, settings)
        return "relate", counts, None, time.perf_counter() - started
    except RelateError as e:
        reason = unreachable_reason(e)
        if reason is None:
            raise
    log.warning("falling back to Bolt reads: %s", reason)
    reset_store(run)
    run.manifest.fallback("pull", Route.BOLT, reason)
    run.save()
    started = time.perf_counter()
    counts = _bolt_pull(run, settings)
    return "bolt", counts, reason, time.perf_counter() - started


def _relate_pull(run: NextActionRun, settings) -> PullCounts:
    store = run.paths.store.resolve()
    with credentials_file(settings) as creds:
        result = relate_cli(["pull", "--from", str(creds), "--query", PULL_QUERY, "--database", str(store),
                             *plaintext_flag(settings)], settings=settings)
    return parse_summary(result.stdout)


def _bolt_pull(run: NextActionRun, settings) -> PullCounts:
    """The same statements over Bolt into the empty run store, keyed by the pack's labels (the core's writer and its
    readers take the keys as an argument, and are reused with `KEYED`)."""
    conn = open_store(run.paths.store)
    try:
        for label, key in KEYED.items():
            conn.execute(unique_constraint(label, key))  # first, so the relationship lookups use the index
        chunk = max(1, settings.load_start_rows)
        driver = neo4j_driver(settings)
        try:
            writer = Writer(conn, KEYED, chunk)
            run_jobs(driver, settings.neo4j_database, [(tuple(pull_statements()), {})], KEYED, chunk, True, writer)
        finally:
            driver.close()
    finally:
        conn.close()
    return PullCounts(nodes=len(writer.seen), relationships=writer.relationships, constraints=len(KEYED))
