"""The pack's seed loader: the generator's frames into Neo4j over Bolt (page 09, "Loading the seed"; decision 59).

    python -m lab.packs.next_action load --frames data/next_action/seed

Like `python -m lab.packs.fraud.generator.load` (decision 52) and outside the lab's push: it fills an empty database, or one that holds
this pack's labels and nothing else, from the same seed (the fingerprint in `generator.json` matches the one stored on
the database's `NextActionSeed` marker node). Anything else is refused before anything is written: another label (the payments
seed's included), a relationship type outside `RELS`, or another seed's data. It merges on each key, so a second run
creates nothing. It writes the same graph `graphdata.store.build_store` writes into Relate, from the same
`node_rows`/`rel_rows`, and creates a uniqueness constraint per label, IF NOT EXISTS.

The marker is written first, right after the guard passes, so a load that stopped part way can be finished from the same
seed and no other: the guard reads the marker, and a database with data but no marker is refused. The pack's own
write-backs (`MapCluster`, `ReplayStep`, `NextActionRun`, and `SPLITS_INTO`, `HAS_MEMBER`, `RECOMMENDED`,
`HAS_REPLAY_STEP`, `REPLAY_NEXT`, `REPLAY_CHOSE`) are the pack's names too, so a database that has had a run pushed to
it still passes, and loading again creates none of the customer's nodes twice.

One database for both examples, opt-in: Neo4j Community and Aura Free hold one database, so `--alongside fraud` (or
`LAB_NEXT_ACTION_SEED_ALONGSIDE=fraud`) also lets the database hold the fraud example's exact labels and relationship
types, its write-backs included. This seed's own data still needs its `NextActionSeed` marker; a database that holds
only the fraud example's data is empty for this seed. Without the option the guard is as strict as ever. The fraud
names are listed here, not imported: the two examples never import each other; a test holds the lists to its own.

The data track owns this file and builds it, with a live test that loads twice and finds nothing new.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from lab.packs.next_action.contracts.frames import META_FILE, GeneratorMeta
from lab.packs.next_action.contracts.graph import (
    MAP_CLUSTER_KEY,
    MAP_CLUSTER_LABEL,
    NEXT_ACTION_RUN_KEY,
    NEXT_ACTION_RUN_LABEL,
    NODES,
    RELS,
    REPLAY_STEP_KEY,
    REPLAY_STEP_LABEL,
    SEED_KEY,
    SEED_LABEL,
    WRITE_TYPES,
)
from lab.packs.next_action.graphdata.store import KEY_OF, node_rows, rel_rows
from lab.packs.next_action.sim.writer import fingerprint_of, read_frames
from lab.roundtrip.queries import ident
from lab.settings import Settings, get_settings

Read = Callable[..., list[dict]]  # (query, **params) -> rows

# The seed's labels and types, and the pack's own write-backs: what the guard lets a database hold.
LABELS = [*(n.label for n in NODES), MAP_CLUSTER_LABEL, REPLAY_STEP_LABEL, NEXT_ACTION_RUN_LABEL, SEED_LABEL]
TYPES = [*(r.type for r in RELS), *WRITE_TYPES]
# The fraud example's labels and types (lab/packs/fraud: its seed and its write-backs), for `--alongside fraud` only.
FRAUD = "fraud"
FRAUD_LABELS = ("Account", "Device", "Email", "Address", "Alert", "RiskCommunity", "LabRun")
FRAUD_TYPES = ("USES_DEVICE", "HAS_EMAIL", "HAS_ADDRESS", "TX", "ALERT_ON", "IN_RISK_COMMUNITY")
ALONGSIDE = ("", FRAUD)
CONSTRAINT_KEYS = {**KEY_OF, MAP_CLUSTER_LABEL: MAP_CLUSTER_KEY, REPLAY_STEP_LABEL: REPLAY_STEP_KEY,
                   NEXT_ACTION_RUN_LABEL: NEXT_ACTION_RUN_KEY, SEED_LABEL: SEED_KEY}


class Refused(RuntimeError):
    """The target database holds something that is not this seed."""


def check_target(read: Read, fingerprint: str, alongside: str = "") -> str:
    """'empty' or 'this seed', or with `alongside="fraud"` 'alongside fraud' when the database holds the fraud example's
    data and none of this seed's yet; raises `Refused` naming what it found otherwise. Reads only."""
    if alongside not in ALONGSIDE:
        raise ValueError(f"--alongside takes {FRAUD!r} or nothing, not {alongside!r}")
    if read("MATCH (n) RETURN count(n) AS n")[0]["n"] == 0:
        return "empty"
    labels, types = (LABELS, TYPES) if not alongside else ([*LABELS, *FRAUD_LABELS], [*TYPES, *FRAUD_TYPES])
    found = read("MATCH (n) WHERE NOT (size(labels(n)) = 1 AND labels(n)[0] IN $labels) "
                 "RETURN count(n) AS n, collect(DISTINCT labels(n))[..5] AS labels", labels=labels)[0]
    if found["n"]:
        raise Refused(f"{found['n']} nodes with labels that are not this pack's, such as {found['labels']}")
    found = read("MATCH ()-[r]->() WHERE NOT type(r) IN $types "
                 "RETURN count(r) AS n, collect(DISTINCT type(r))[..5] AS types", types=types)[0]
    if found["n"]:
        raise Refused(f"{found['n']} relationships of types that are not this pack's, such as {found['types']}")
    markers = [r["fingerprint"] for r in read(f"MATCH (s:{SEED_LABEL}) RETURN s.{SEED_KEY} AS fingerprint")]
    if not markers:
        if alongside and not read("MATCH (n) WHERE labels(n)[0] IN $labels RETURN count(n) AS n", labels=LABELS)[0]["n"]:
            return "alongside fraud"  # the fraud example's data only: nothing of this seed yet
        raise Refused(f"data but no {SEED_LABEL} marker, so it is not known to be this seed")
    others = sorted({m for m in markers if m != fingerprint})
    if others:
        raise Refused(f"another seed: the {SEED_LABEL} marker says {others[0][:12]}, this one is {fingerprint[:12]}")
    return "this seed"


def constraint_statements() -> list[str]:
    return [f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{ident(label)}) REQUIRE n.{ident(key)} IS UNIQUE"
            for label, key in CONSTRAINT_KEYS.items()]


def merge_node(label: str) -> str:
    return (f"UNWIND $rows AS r MERGE (n:{ident(label)} {{{ident(KEY_OF[label])}: r.key}}) "
            "ON CREATE SET n += r.props")


def merge_rel(spec) -> str:
    return (f"UNWIND $rows AS r MATCH (a:{ident(spec.start)} {{{ident(KEY_OF[spec.start])}: r.s}}) "
            f"MATCH (b:{ident(spec.end)} {{{ident(KEY_OF[spec.end])}: r.e}}) MERGE (a)-[:{ident(spec.type)}]->(b)")


def _chunks(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def load(frames_dir: Path, settings: Settings | None = None, *, batch: int = 5000, alongside: str | None = None
         ) -> dict[str, int]:
    """Check the target, create the constraints, merge the nodes then the relationships, write the `NextActionSeed` marker.
    Returns what landed and what was created, per label and type: `landed:<name>` and `created:<name>`, and the totals
    `landed` and `created`. A second load of the same seed has `created` 0. `alongside` ("fraud") also accepts the fraud
    example's data in the same database; None reads `LAB_NEXT_ACTION_SEED_ALONGSIDE`, empty by default."""
    from lab.common.neo4j import neo4j_driver

    s = settings or get_settings()
    beside = (s.next_action_seed_alongside if alongside is None else alongside).strip()
    if beside not in ALONGSIDE:
        raise ValueError(f"LAB_NEXT_ACTION_SEED_ALONGSIDE and --alongside take {FRAUD!r} or nothing, not {beside!r}")
    meta = GeneratorMeta.model_validate_json((Path(frames_dir) / META_FILE).read_text(encoding="utf-8"))
    frames, _ = read_frames(Path(frames_dir))
    if fingerprint_of(Path(frames_dir)) != meta.fingerprint:
        raise Refused(f"{frames_dir} does not match its generator.json: the frames changed after they were generated")
    driver = neo4j_driver(s)
    try:
        with driver.session(database=s.neo4j_database) as session:
            def read(query: str, **params) -> list[dict]:
                return session.execute_read(lambda tx: tx.run(query, params).data())

            def write(statement: str, rows: list[dict] | None = None, **params) -> tuple[int, int]:
                c = session.execute_write(lambda tx: tx.run(statement, rows=rows or [], **params).consume()).counters
                return c.nodes_created, c.relationships_created

            check_target(read, meta.fingerprint, beside)  # refuses before anything is written
            for statement in constraint_statements():
                write(statement)
            out: dict[str, int] = {}
            marked = write(f"MERGE (m:{SEED_LABEL} {{{SEED_KEY}: $fingerprint}}) ON CREATE SET m.version = $version, "
                           "m.size = $size, m.seed = $seed", fingerprint=meta.fingerprint, version=meta.version,
                           size=meta.size, seed=meta.seed)[0]
            out[f"landed:{SEED_LABEL}"], out[f"created:{SEED_LABEL}"] = 1, marked
            for spec in NODES:
                rows = node_rows(frames, spec)
                made = sum(write(merge_node(spec.label), chunk)[0] for chunk in _chunks(rows, batch))
                out[f"landed:{spec.label}"], out[f"created:{spec.label}"] = len(rows), made
            for rel in RELS:
                rows = rel_rows(frames, rel)
                made = sum(write(merge_rel(rel), chunk)[1] for chunk in _chunks(rows, batch))
                out[f"landed:{rel.type}"], out[f"created:{rel.type}"] = len(rows), made
    finally:
        driver.close()
    out["landed"] = sum(v for k, v in out.items() if k.startswith("landed:"))
    out["created"] = sum(v for k, v in out.items() if k.startswith("created:"))
    return out
