"""The fraud example's way out, step one: results into the run's push store (page 01, "Stage"; decisions 22 and 23).

`stage(run, df, key, kind)` takes one table with a key column and writes it into `run.paths.push_store` through
`run.push_store()`. Nothing here touches the run store, the master graph or `relate`. The push store holds only
keys, `risk_*` properties and the lab's own `Alert`, `RiskCommunity` and `LabRun` nodes with their links, and has a
uniqueness constraint per label, so `relate push` can merge on keys. The checks and the loading that do not depend on
these shapes are in `lab.roundtrip.stage`.

Three kinds, all MERGEd by key, so staging the same table twice changes nothing:

| kind | key column | other columns | writes |
|---|---|---|---|
| `account` | the mapping's account key | `risk_*`, checked by `staged_errors` | the account, with its `risk_*`, `risk_run_id`, `risk_at` |
| `alert` | `alert_key` | `account_key` (required), the rest of `ALERT_PROPS` | `(:Alert)-[:ALERT_ON]->(account)` |
| `community` | `community_key` | `member_keys` (required, a list), the rest of `COMMUNITY_PROPS` | `(account)-[:IN_RISK_COMMUNITY]->(:RiskCommunity)`, `risk_community_key` on each member |

Maps (evidence, score parts, factor lists) are stored as JSON strings and lists of floats stay lists of floats.
Timestamps are UTC ISO-8601 strings only; any date or datetime value is refused, because `relate push` 1.0.1 fails
with HTTP 400 on a zoned datetime (decision 23). A null value is left out, not written: in Cypher `SET n += {p: null}`
removes the property.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, get_args

import polars as pl

from lab.common.ids import iso_utc
from lab.common.log import get_logger
from lab.common.store import rows
from lab.packs.fraud.contracts.graph import (
    ALERT_KEY,
    ALERT_LABEL,
    ALERT_ON,
    ALERT_PROPS,
    COMMUNITY_KEY,
    COMMUNITY_LABEL,
    COMMUNITY_PROPS,
    IN_COMMUNITY,
    LABRUN_KEY,
    LABRUN_LABEL,
    Disposition,
    GraphMapping,
)
from lab.packs.fraud.contracts.staged import StagedKind, staged_errors
from lab.roundtrip.indexes import unique_constraint
from lab.roundtrip.queries import ident
from lab.roundtrip.stage import (
    INTS,
    TEXT,
    NodeShape,
    RelShape,
    StagedError,
    bad_floats,
    fill,
    load_frame,
    next_parquet,
    prepare_lab_node,
    record_stage,
    temporal_columns,
    temporal_error,
)
from lab.settings import get_settings

if TYPE_CHECKING:
    from lab.packs.fraud.run import Run

log = get_logger("roundtrip.stage")

MEMBER_KEYS = "member_keys"
DISPOSITIONS = get_args(Disposition)


# ---- what the push store holds ---------------------------------------------------------------------------------
def account_shape(mapping: GraphMapping) -> NodeShape:
    return NodeShape(mapping.account_label, mapping.account_key)


ALERT_SHAPE = NodeShape(ALERT_LABEL, ALERT_KEY)
COMMUNITY_SHAPE = NodeShape(COMMUNITY_LABEL, COMMUNITY_KEY)
LABRUN_SHAPE = NodeShape(LABRUN_LABEL, LABRUN_KEY)


def node_shapes(mapping: GraphMapping) -> list[NodeShape]:
    """The labels a push sends, in the order it sends them. `LabRun` is its own push and is not here."""
    return [account_shape(mapping), ALERT_SHAPE, COMMUNITY_SHAPE]


def rel_shapes(mapping: GraphMapping) -> list[RelShape]:
    account = account_shape(mapping)
    return [RelShape(ALERT_ON, ALERT_SHAPE, account), RelShape(IN_COMMUNITY, account, COMMUNITY_SHAPE)]


def ensure_push_constraints(conn, mapping: GraphMapping) -> None:
    """A uniqueness constraint per label in the push store (decision 22). Idempotent."""
    for shape in (*node_shapes(mapping), LABRUN_SHAPE):
        conn.execute(unique_constraint(shape.label, shape.key))


def push_store_counts(conn, mapping: GraphMapping) -> dict[str, int]:
    """What is staged, counted in the push store. All zeros means there is nothing to review or push."""
    a = f"(a:{ident(mapping.account_label)})"
    count = lambda q: rows(conn, q)[0]["n"]  # noqa: E731
    accounts = count(f"MATCH {a} RETURN count(a) AS n")
    alerts = count(f"MATCH (n:{ident(ALERT_LABEL)}) RETURN count(n) AS n")
    communities = count(f"MATCH (n:{ident(COMMUNITY_LABEL)}) RETURN count(n) AS n")
    vectors = count(f"MATCH {a} WHERE a.risk_embedding IS NOT NULL RETURN count(a) AS n") + count(
        f"MATCH (n:{ident(COMMUNITY_LABEL)}) WHERE n.embedding IS NOT NULL RETURN count(n) AS n"
    )
    dispositions = sum(
        count(f"MATCH (n:{ident(label)}) WHERE n.risk_disposition IS NOT NULL RETURN count(n) AS n")
        for label in (mapping.account_label, ALERT_LABEL, COMMUNITY_LABEL)
    )
    return {
        "accounts": accounts,
        "accounts_scored": count(f"MATCH {a} WHERE a.risk_score IS NOT NULL RETURN count(a) AS n"),
        "alerts": alerts,
        "communities": communities,
        "vectors": vectors,
        "dispositions": dispositions,
        "relationships": count("MATCH ()-[r]->() RETURN count(r) AS n"),
    }


def has_staged(counts: dict[str, int]) -> bool:
    return bool(counts["accounts"] + counts["alerts"] + counts["communities"])


# ---- validation ------------------------------------------------------------------------------------------------
def _prepare_account(run: Run, df: pl.DataFrame, key: str) -> pl.DataFrame:
    temporal = temporal_columns(df)
    errors = [e for e in staged_errors(df, key) if not any(f"column {n!r}" in e for n, _ in temporal)]
    errors += [temporal_error(name, what) for name, what in temporal]
    if not errors:
        for name in df.columns:
            if name != key and (why := bad_floats(df[name])):
                errors.append(f"column {name!r} {why}")
        df = fill(df, "risk_run_id", run.id, errors, must_equal=True)
        df = fill(df, "risk_at", iso_utc(), errors, must_equal=False)
    if errors:
        raise StagedError(errors)
    return df


def _members(df: pl.DataFrame, key: str) -> pl.DataFrame:
    """The community table's member lists, checked. Raises StagedError."""
    errors: list[str] = []
    dtype = df.schema[MEMBER_KEYS]
    if not isinstance(dtype, pl.List) or not (dtype.inner in TEXT or dtype.inner in INTS):
        raise StagedError([f"column {MEMBER_KEYS!r} must be a list of account keys, not {dtype}"])
    sizes = df[MEMBER_KEYS].list.len()
    empty = df.filter(sizes == 0)[key].to_list()
    if empty:
        errors.append(f"communities with no members: {empty[:5]}")
    if df[MEMBER_KEYS].list.eval(pl.element().is_null()).list.any().any():
        errors.append(f"column {MEMBER_KEYS!r} has null keys")
    if errors:
        raise StagedError(errors)
    return df


# ---- writing ---------------------------------------------------------------------------------------------------
def _prop_rows(part: pl.DataFrame, key: str, drop: set[str] = frozenset()) -> list[dict]:
    """`{"key", "props"}` rows. A null is left out: `SET n += {p: null}` would remove the property."""
    out = []
    for rec in part.to_dicts():
        props = {k: v for k, v in rec.items() if k != key and k not in drop and v is not None}
        row = {"key": rec[key], "props": props}
        if "account_key" in rec:  # an alert's account, for the ALERT_ON link
            row["account"] = rec["account_key"]
        out.append(row)
    return out


def stage(run: Run, df: pl.DataFrame, key: str, kind: str = "account") -> int:
    """Write one results table into the push store. Returns the rows staged.

    Raises `StagedError` (a ValueError with `.errors`) when the table breaks the contract; nothing is written then.
    For `alert` and `community` the key column is fixed (`alert_key`, `community_key`); `key` may be that name or the
    account key the facade passes by default.
    """
    kind = StagedKind(kind)
    mapping = run.recipe.graph
    settings = get_settings()
    shape = {StagedKind.ACCOUNT: account_shape(mapping), StagedKind.ALERT: ALERT_SHAPE,
             StagedKind.COMMUNITY: COMMUNITY_SHAPE}[kind]
    if kind is not StagedKind.ACCOUNT and key not in (shape.key, mapping.account_key):
        raise StagedError([f"{kind.value} tables are keyed by {shape.key!r}, not {key!r}"])
    key = shape.key if kind is not StagedKind.ACCOUNT else key

    counts: dict[str, int]
    if kind is StagedKind.ACCOUNT:
        df = _prepare_account(run, df, key)
        statement = (
            f"UNWIND $rows AS r MERGE (n:{ident(shape.label)} {{{ident(shape.key)}: r.key}}) SET n += r.props"
        )
        counts = {"accounts": df.height}
    elif kind is StagedKind.ALERT:
        df = prepare_lab_node(run, df, key, ALERT_PROPS, ("account_key",), set(), "alert")
        account = account_shape(mapping)
        statement = (
            f"UNWIND $rows AS r MERGE (n:{ident(shape.label)} {{{ident(shape.key)}: r.key}}) SET n += r.props "
            f"WITH n, r MERGE (a:{ident(account.label)} {{{ident(account.key)}: r.account}}) "
            f"MERGE (n)-[:{ident(ALERT_ON)}]->(a)"
        )
        counts = {"alerts": df.height}
    else:
        if MEMBER_KEYS not in df.columns:
            raise StagedError([f"a community table needs a {MEMBER_KEYS!r} column"])
        df = prepare_lab_node(run, df, key, COMMUNITY_PROPS, (MEMBER_KEYS,), {MEMBER_KEYS}, "community")
        df = _members(df, key)
        statement = (
            f"UNWIND $rows AS r MERGE (n:{ident(shape.label)} {{{ident(shape.key)}: r.key}}) SET n += r.props"
        )
        counts = {"communities": df.height}

    if df.height == 0:
        return 0
    conn = run.push_store()
    ensure_push_constraints(conn, mapping)
    drop = {MEMBER_KEYS} if kind is StagedKind.COMMUNITY else set()
    try:
        load_frame(conn, statement, df, lambda part: _prop_rows(part, key, drop), settings)
        if kind is StagedKind.COMMUNITY:
            account = account_shape(mapping)
            link = (
                f"UNWIND $rows AS r MERGE (a:{ident(account.label)} {{{ident(account.key)}: r.member}}) "
                f"MERGE (c:{ident(COMMUNITY_LABEL)} {{{ident(COMMUNITY_KEY)}: r.community}}) "
                f"MERGE (a)-[:{ident(IN_COMMUNITY)}]->(c) SET a.risk_community_key = r.community"
            )
            members = df.select(pl.col(key).alias("community"), pl.col(MEMBER_KEYS)).explode(MEMBER_KEYS).rename(
                {MEMBER_KEYS: "member"}
            )
            load_frame(conn, link, members, lambda part: part.to_dicts(), settings)
            counts["members"] = members.height
    except Exception as e:
        run.manifest.fail("stage", f"{type(e).__name__}: {e}"[:500])
        run.save()
        raise
    df.write_parquet(next_parquet(run, kind.value))
    record_stage(run, counts)
    log.info("staged %d %s rows in the push store of %s", df.height, kind.value, run.id)
    return df.height


def stage_disposition(run: Run, kind: str, key: Any, disposition: str, by: str) -> None:
    """The reviewer's decision, staged to travel with the next push (page 04).

    Sets `risk_disposition`, `risk_disposition_by` and `risk_disposition_at` on the account, alert or community
    in the push store. An account is MERGEd by key when it is not there yet, and carries this run's `risk_run_id`
    either way, so `retract` finds an account whose only result is a disposition; an alert or community must already
    be staged (they have their own `run_id`). The decision reaches the master graph only with a push.
    """
    kind = StagedKind(kind)
    if disposition not in DISPOSITIONS:
        raise ValueError(f"disposition must be one of {list(DISPOSITIONS)}, not {disposition!r}")
    if not by or not str(by).strip():
        raise ValueError("a disposition records who made it: `by` is empty")
    mapping = run.recipe.graph
    shape = {StagedKind.ACCOUNT: account_shape(mapping), StagedKind.ALERT: ALERT_SHAPE,
             StagedKind.COMMUNITY: COMMUNITY_SHAPE}[kind]
    conn = run.push_store()
    ensure_push_constraints(conn, mapping)
    params = {"key": key, "d": disposition, "by": str(by), "at": iso_utc(), "run": run.id}
    sets = "n.risk_disposition = $d, n.risk_disposition_by = $by, n.risk_disposition_at = $at"
    label, prop = ident(shape.label), ident(shape.key)
    if kind is StagedKind.ACCOUNT:
        conn.execute(f"MERGE (n:{label} {{{prop}: $key}}) SET {sets}, n.risk_run_id = $run", params)
    else:
        hit = rows(conn, f"MATCH (n:{label} {{{prop}: $key}}) SET {sets} RETURN count(n) AS c", params)[0]["c"]
        if not hit:
            raise ValueError(f"no staged {kind.value} {key!r} in the push store of {run.id}; stage it first")
    record_stage(run, {"dispositions": 1})
