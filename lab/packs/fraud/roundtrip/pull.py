"""The fraud example's way in: the recipe's broad slice from the master graph into the run's fresh store (page 01,
"Pull").

`pull(run)` runs `relate pull` over the HTTP Query API. If that endpoint cannot be reached it falls back to
parallel Bolt reads, loaded into the same empty store, and records the fallback with its reason on the manifest.
Either way it then makes sure the account key is unique in the run store and creates the search indexes. The
mechanics (the empty-store check, the choice of route, the Bolt readers and the one writer) are in `lab.roundtrip.pull`;
this module gives them the payments mapping's keys and statements.

Nothing here writes to the master graph. Both routes only read.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from lab.common.log import get_logger
from lab.common.neo4j import neo4j_driver
from lab.contracts.manifest import Route
from lab.packs.fraud.roundtrip.indexes import INDEX_NAMES, create_indexes, ensure_account_constraint
from lab.packs.fraud.roundtrip.queries import (
    account_keys_statement,
    pull_statements,
    schema_statements,
    selected_links,
)
from lab.roundtrip.indexes import unique_constraint
from lab.roundtrip.pull import (
    PullCounts,
    PullResult,
    Writer,
    fetch,
    key_ranges,
    require_empty,
    reset_store,
    run_jobs,
)
from lab.roundtrip.queries import KEY_HI, KEY_LO, PullStatements
from lab.settings import Settings, get_settings

if TYPE_CHECKING:
    from lab.packs.fraud.run import Run

log = get_logger("roundtrip.pull")


def pull(run: Run) -> PullResult:
    """Pull the recipe's broad slice into `run.paths.store`, then create its indexes.

    Refuses a store that already holds nodes. A failed pull leaves no store behind, so it can be run again. If only
    the index step fails, the pulled store stays and the `indexes` step is marked failed. The run store's writable
    connection (`run.store()`) is left open for the steps that follow.
    """
    settings = get_settings()
    mapping, spec = run.recipe.graph, run.recipe.pull
    stmts = pull_statements(mapping, spec)  # a bad recipe fails here, before anything is touched
    require_empty(run)

    manifest = run.manifest
    manifest.start("pull")
    run.save()
    run.close()  # `relate pull` is the store's one writer while it runs
    try:
        counts, route, reason, seconds = fetch(run, stmts, settings, bolt_pull)
        conn = run.store()
        if ensure_account_constraint(conn, mapping):
            counts.constraints += 1
    except Exception as e:
        manifest.fail("pull", f"{type(e).__name__}: {e}"[:500])
        run.save()
        reset_store(run)
        raise
    if route is Route.RELATE:
        manifest.routes["pull"] = Route.RELATE
    # Relate's "reused" counts are not on the manifest: wave 1 found them unreliable, and the Run screen showed them
    # as a number to trust. `PullResult` and the log keep them.
    manifest.finish(
        "pull",
        {"nodes": counts.nodes, "relationships": counts.relationships, "constraints": counts.constraints},
        note=f"route {route.value}, {seconds:.1f}s",
    )
    run.save()
    log.info("pulled %d nodes and %d relationships by %s in %.1fs (relate's reused counts, unreliable: %d nodes, "
             "%d relationships)", counts.nodes, counts.relationships, route.value, seconds, counts.reused_nodes,
             counts.reused_relationships)

    manifest.start("indexes")
    run.save()
    try:
        created = create_indexes(conn, settings, mapping)
    except Exception as e:
        manifest.fail("indexes", f"{type(e).__name__}: {e}"[:500])
        run.save()
        raise
    manifest.finish("indexes", {"indexes": len(INDEX_NAMES), "created": len(created)})
    run.save()

    return PullResult(
        route=route, nodes=counts.nodes, relationships=counts.relationships, constraints=counts.constraints,
        seconds=seconds, reused_nodes=counts.reused_nodes, reused_relationships=counts.reused_relationships,
        indexes=list(INDEX_NAMES), reason=reason,
    )


def _keyed_labels(run: Run) -> dict[str, str]:
    """label -> key property, for the labels a pull can join on: the account, then identifiers."""
    m, spec = run.recipe.graph, run.recipe.pull
    links = selected_links(m, spec) if spec.mode == "schema" else m.identifiers
    keyed = {m.account_label: m.account_key}
    for link in links:
        keyed.setdefault(link.label, link.key)
    return keyed


def bolt_pull(run: Run, stmts: PullStatements, settings: Settings) -> PullCounts:
    """Read the same slice over Bolt and load it into the empty run store.

    Schema mode takes the account keys first, splits the sorted list into up to MAX_WORKERS disjoint ranges and
    reads each range on its own session. A cypher pull cannot be split, so one reader runs its statements.
    """
    m, spec = run.recipe.graph, run.recipe.pull
    keyed = _keyed_labels(run)
    conn = run.store()
    for label, key in keyed.items():
        conn.execute(unique_constraint(label, key))  # first, so the relationship lookups below use the index
    chunk = max(1, settings.load_start_rows)

    driver = neo4j_driver(settings)
    try:
        if spec.mode == "schema":
            with driver.session(database=settings.neo4j_database) as session:
                keys = [r["k"] for r in session.run(account_keys_statement(m))]
            ranged = schema_statements(m, spec, key_range=True)
            jobs = [(ranged.statements, {**ranged.params, KEY_LO: lo, KEY_HI: hi}) for lo, hi in key_ranges(keys)]
            single_stream = False  # each relationship has one source account, so ranges never overlap
        else:
            jobs = [(stmts.statements, dict(stmts.params))]
            single_stream = True
        writer = Writer(conn, keyed, chunk)
        run_jobs(driver, settings.neo4j_database, jobs, keyed, chunk, single_stream, writer)
    finally:
        driver.close()
    log.info("bolt load: %d rows in %d commits, largest %d, %d refused", writer.stats.rows, writer.stats.batches,
             writer.stats.largest_batch, writer.stats.refusals)
    return PullCounts(nodes=len(writer.seen), relationships=writer.relationships, constraints=len(keyed))


__all__ = ["bolt_pull", "pull"]
