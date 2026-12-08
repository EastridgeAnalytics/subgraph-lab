"""Stage one table of a spec's kind into the run's push store (page 01, "Stage").

`stage(run, spec, kind, df)` checks the table against its primitive, refuses it with every problem before anything is
written (`StagedError`, 422), and otherwise writes it into `run.push_store()`:

| Primitive | Writes in the push store |
|---|---|
| `PropertyTarget` | `(:label {key})` with its `<prefix>*` columns, `<prefix>run_id` and `<prefix>at` |
| `OwnNode` | `(:label {key})` with its columns, `run_id` and `created_at` |
| `Relationship` | `(start)-[:type]->(end)` with its columns (and its key and stamps), both ends MERGEd by key |

The rules every kind keeps:

- **A table is that kind's whole set.** Staging a kind again replaces what it staged before: a property target's
  `<prefix>*` properties come off the nodes the new table leaves out, an own node the new table leaves out is deleted
  with its relationships, and a relationship kind's links are the new table's. A customer node left with only its key
  and no relationship is dropped from the push store. An empty table clears the kind.
- **Staging the same table twice changes nothing, stamps included.** A row that did not change keeps the stamp it was
  first staged with (`<prefix>at`, `created_at`).
- **Relate pushes a relationship only when both ends are in the push store**, so staging MERGEs both: a customer end
  bare, by key (its key is checked on the master graph before a push), an own end only when that node is already
  staged, since a bare own node would carry no run id and no retract could find it.
- **Values travel as the Query API carries them.** A NaN or infinite float, a null inside a float list, and a date or
  datetime are refused (decision 23: timestamps are UTC ISO-8601 strings); a map, or a list that is not all floats,
  becomes a JSON string; a list of floats stays a list. Keys are strings or integers, never null, never repeated.

The push store gets the spec's constraints first (`WritebackSpec.push_store_constraints`), IF NOT EXISTS. A copy of each
table goes to `run.paths.staged` as Parquet, named by its content, and the manifest's `stage` step gets the push store's
counts per kind; a push that stopped halfway is forgotten (`lab.roundtrip.ledger.invalidate`).
"""
from __future__ import annotations

from typing import Any

import polars as pl

from lab.common.ids import canonical_json, iso_utc, sha1_hex
from lab.common.log import get_logger
from lab.common.store import rows
from lab.contracts.manifest import StepStatus
from lab.roundtrip import ledger
from lab.roundtrip.loader import load_rows
from lab.roundtrip.push import settled
from lab.roundtrip.queries import ident
from lab.roundtrip.stage import FLOATS, INTS, TEXT, StagedError, bad_floats, fill, temporal_error
from lab.settings import get_settings
from lab.writeback.common import WritebackRun
from lab.writeback.spec import (
    CREATED_AT,
    RUN_ID,
    OwnNode,
    Primitive,
    PropertyTarget,
    Relationship,
    WritebackSpec,
)

log = get_logger("writeback.stage")


def relationship_key(run_id: str, start: Any, end: Any) -> str:
    """sha1(run_id | start key | end key): the key of a keyed relationship, one per run and pair (decision 61)."""
    return sha1_hex(f"{run_id}|{start}|{end}")


def ensure_push_constraints(conn, spec: WritebackSpec) -> None:
    for statement in spec.push_store_constraints():
        conn.execute(statement)


# ---- the checks ----------------------------------------------------------------------------------------------------
def _has_temporal(dtype: pl.DataType) -> bool:
    if dtype.is_temporal():
        return True
    if isinstance(dtype, pl.List | pl.Array):
        return _has_temporal(dtype.inner)
    if isinstance(dtype, pl.Struct):
        return any(_has_temporal(f.dtype) for f in dtype.fields)
    return False


def _is_float_list(dtype: pl.DataType) -> bool:
    return isinstance(dtype, pl.List) and dtype.inner in FLOATS


def _find_temporal(value: Any) -> str | None:
    import datetime as dt

    if isinstance(value, dt.datetime | dt.date | dt.time | dt.timedelta):
        return type(value).__name__
    if isinstance(value, dict):
        return next((t for v in value.values() if (t := _find_temporal(v))), None)
    if isinstance(value, list | tuple):
        return next((t for v in value if (t := _find_temporal(v))), None)
    return None


def _as_json(series: pl.Series, errors: list[str]) -> pl.Series:
    out: list[str | None] = []
    for v in series.to_list():
        if v is None:
            out.append(None)
            continue
        if what := _find_temporal(v):
            errors.append(temporal_error(series.name, what))
            return series
        out.append(canonical_json(v))
    return pl.Series(series.name, out, dtype=pl.String)


def _values(df: pl.DataFrame, skip: set[str], errors: list[str]) -> pl.DataFrame:
    """Every column but `skip`, checked and made ready to travel (maps and non-float lists become JSON strings)."""
    for name, dtype in df.schema.items():
        if name in skip:
            continue
        if _has_temporal(dtype):
            errors.append(temporal_error(name, str(dtype)))
        elif dtype == pl.Object or isinstance(dtype, pl.Struct) or (isinstance(dtype, pl.List) and not _is_float_list(dtype)):
            df = df.with_columns(_as_json(df[name], errors))
        elif dtype in FLOATS or _is_float_list(dtype):
            if why := bad_floats(df[name]):
                errors.append(f"column {name!r} {why}")
        elif dtype in INTS or dtype in TEXT or dtype == pl.Boolean or dtype == pl.Null:
            continue
        else:
            errors.append(f"column {name!r} has type {dtype}; use a number, string, boolean, list of floats, or a map or "
                          "list (stored as JSON)")
    return df


def _key_errors(df: pl.DataFrame, column: str, what: str, unique: bool = True) -> list[str]:
    if column not in df.columns:
        return [f"no {what} column {column!r}; columns are {df.columns}"]
    errors = []
    if df[column].null_count():
        errors.append(f"{what} column {column!r} has {df[column].null_count()} nulls")
    if unique and df[column].n_unique() != df.height:
        errors.append(f"{what} column {column!r} has {df.height - df[column].n_unique()} duplicate keys")
    if df.schema[column] not in (*TEXT, *INTS):
        errors.append(f"{what} column {column!r} has type {df.schema[column]}; keys are strings or integers")
    return errors


def _primitive(spec: WritebackSpec, kind: str) -> Primitive:
    found = spec.kinds.get(kind)
    if found is None:
        raise StagedError([f"no kind {kind!r} in the {spec.name} spec; kinds are {list(spec.kinds)}"])
    return found


def _check_target(run: WritebackRun, t: PropertyTarget, df: pl.DataFrame) -> pl.DataFrame:
    errors = _key_errors(df, t.key, "key")
    if errors and errors[0].startswith("no "):
        raise StagedError(errors)
    stamps = (t.run_property, t.at_property)
    for name in df.columns:
        if name == t.key:
            continue
        if not name.startswith(t.prefix):
            errors.append(f"column {name!r} does not start with {t.prefix!r}: a {t.kind} table holds the key {t.key!r} "
                          f"and {t.prefix}* columns only")
        elif t.allowed is not None and name not in (*t.allowed, *stamps):
            errors.append(f"column {name!r} is not a {t.kind} property; allowed: {sorted({*t.allowed, *stamps})}")
    if not errors:
        df = _values(df, {t.key}, errors)
    if not errors:
        df = fill(df, t.run_property, run.id, errors, must_equal=True)
        df = fill(df, t.at_property, iso_utc(), errors, must_equal=False)
    if errors:
        raise StagedError(errors)
    return df


def _check_node(run: WritebackRun, n: OwnNode, df: pl.DataFrame) -> pl.DataFrame:
    errors = _key_errors(df, n.key, "key")
    if errors and errors[0].startswith("no "):
        raise StagedError(errors)
    for name in n.required:
        if name not in df.columns:
            errors.append(f"a {n.kind} table needs a {name!r} column")
        elif df[name].null_count():
            errors.append(f"column {name!r} has {df[name].null_count()} nulls")
    known = {n.key, *n.allowed, *n.required, RUN_ID, CREATED_AT}
    for name in df.columns:
        if name not in known:
            errors.append(f"column {name!r} is not a {n.kind} property; allowed: {sorted(known - {n.key})}")
    if not errors:
        df = _values(df, {n.key}, errors)
    if not errors:
        df = fill(df, RUN_ID, run.id, errors, must_equal=True)
        df = fill(df, CREATED_AT, iso_utc(), errors, must_equal=False)
    if errors:
        raise StagedError(errors)
    return df


def _check_relationship(run: WritebackRun, r: Relationship, df: pl.DataFrame) -> pl.DataFrame:
    s, e = r.start, r.end
    errors = _key_errors(df, s.col, f"{s.label} key", unique=False) + _key_errors(df, e.col, f"{e.label} key",
                                                                                 unique=False)
    if any(x.startswith("no ") for x in errors):
        raise StagedError(errors)
    if not r.key and df.select(s.col, e.col).is_duplicated().any():
        errors.append(f"{int(df.select(s.col, e.col).is_duplicated().sum())} rows repeat a ({s.col}, {e.col}) pair; "
                      f"{r.type} has no key, so it is one relationship per pair")
    stamps = tuple(x for x in (r.run_property, r.at_property) if x)
    known = {s.col, e.col, *stamps, *((r.key,) if r.key else ())}
    for name in df.columns:
        if name in known:
            continue
        if r.allowed is not None:
            if name not in r.allowed:
                errors.append(f"column {name!r} is not a {r.kind} property; allowed: {sorted(r.allowed)}")
        elif not r.prefix:
            errors.append(f"column {name!r}: {r.kind} carries no properties (give it a prefix or an allowed list)")
        elif not name.startswith(r.prefix):
            errors.append(f"column {name!r} does not start with {r.prefix!r}: a {r.kind} table holds the two end keys and "
                          f"{r.prefix}* columns only")
    if not errors:
        df = _values(df, {s.col, e.col, *((r.key,) if r.key else ())}, errors)
    if not errors and r.key:
        want = [relationship_key(run.id, a, b) for a, b in zip(df[s.col], df[e.col], strict=True)]
        if r.key not in df.columns:
            df = df.with_columns(pl.Series(r.key, want, dtype=pl.String))
        elif df.schema[r.key] not in TEXT or df[r.key].to_list() != want:
            errors.append(f"column {r.key!r} must be sha1(run id | {s.col} | {e.col}) for this run "
                          "(`relationship_key`), or absent so the stage fills it (decision 61)")
        if not errors and df[r.key].n_unique() != df.height:
            errors.append(f"{df.height - df[r.key].n_unique()} rows repeat a ({s.col}, {e.col}) pair, so their "
                          f"{r.key!r} repeats")
    if not errors and r.prefix:
        df = fill(df, r.run_property, run.id, errors, must_equal=True)
        df = fill(df, r.at_property, iso_utc(), errors, must_equal=False)
    if errors:
        raise StagedError(errors)
    return df


def checked(run: WritebackRun, spec: WritebackSpec, kind: str, df: pl.DataFrame) -> pl.DataFrame:
    """The table of `kind` checked and filled (stamps, a relationship key), as it would be staged. Raises `StagedError`
    with every problem. Reads and writes nothing."""
    p = _primitive(spec, kind)
    if isinstance(p, PropertyTarget):
        return _check_target(run, p, df)
    if isinstance(p, OwnNode):
        return _check_node(run, p, df)
    return _check_relationship(run, p, df)


# ---- the writes ----------------------------------------------------------------------------------------------------
def _props(rec: dict, drop: set[str]) -> dict[str, Any]:
    """A null is left out: the store holds no nulls, and the old properties were removed first."""
    return {k: v for k, v in rec.items() if k not in drop and v is not None}


def _keep_stamps(old: dict[Any, dict], new: dict[Any, dict], stamp: str | None) -> None:
    """A row that has not changed keeps the stamp it was first staged with, so staging twice changes nothing."""
    if not stamp:
        return
    for key, props in new.items():
        before = old.get(key)
        if before and stamp in before and ({k: v for k, v in before.items() if k != stamp}
                                           == {k: v for k, v in props.items() if k != stamp}):
            props[stamp] = before[stamp]


def _load(conn, statement: str, data: list[dict]) -> int:
    return load_rows(conn, statement, data, start=get_settings().load_start_rows).rows if data else 0


def _remove(conn, label: str, key: str, keys: list, names: list[str]) -> None:
    """Remove `names` from the nodes of `label` whose key is in `keys`."""
    if keys and names:
        conn.execute(f"UNWIND $keys AS k MATCH (n:{ident(label)} {{{ident(key)}: k}}) REMOVE "
                     + ", ".join(f"n.{ident(x)}" for x in names), {"keys": keys})


def _drop_bare(conn, spec: WritebackSpec) -> None:
    """A customer node left in the push store with nothing but its key and no relationship has nothing to push."""
    for label in spec.customer_keys:
        conn.execute(f"MATCH (n:{ident(label)}) WHERE size(keys(n)) = 1 AND NOT (n)--() DELETE n")


def _write_target(conn, spec: WritebackSpec, t: PropertyTarget, df: pl.DataFrame) -> None:
    label, key = ident(t.label), ident(t.key)
    new = {r[t.key]: _props(r, {t.key}) for r in df.to_dicts()}
    old = {r["k"]: {k: v for k, v in r["p"].items() if k.startswith(t.prefix)} for r in rows(
        conn, f"MATCH (n:{label}) WHERE n.{ident(t.run_property)} IS NOT NULL RETURN n.{key} AS k, properties(n) AS p")}
    _keep_stamps(old, new, t.at_property)
    _remove(conn, t.label, t.key, list(old), sorted({name for p in old.values() for name in p}))
    _load(conn, f"UNWIND $rows AS r MERGE (n:{label} {{{key}: r.key}}) SET n += r.props",
          [{"key": k, "props": p} for k, p in new.items()])
    _drop_bare(conn, spec)


def _write_node(conn, spec: WritebackSpec, n: OwnNode, df: pl.DataFrame) -> None:
    label, key = ident(n.label), ident(n.key)
    new = {r[n.key]: _props(r, {n.key}) for r in df.to_dicts()}
    old = {r["k"]: _props(r["p"], {n.key})
           for r in rows(conn, f"MATCH (n:{label}) RETURN n.{key} AS k, properties(n) AS p")}
    _keep_stamps(old, new, CREATED_AT)
    gone = [k for k in old if k not in new]
    if gone:  # a node the new table leaves out goes, with its relationships
        conn.execute(f"UNWIND $keys AS k MATCH (n:{label} {{{key}: k}}) DETACH DELETE n", {"keys": gone})
    kept = [k for k in old if k in new]
    _remove(conn, n.label, n.key, kept, sorted({name for k in kept for name in old[k]}))
    _load(conn, f"UNWIND $rows AS r MERGE (n:{label} {{{key}: r.key}}) SET n += r.props",
          [{"key": k, "props": p} for k, p in new.items()])
    _drop_bare(conn, spec)


def _missing_own_ends(conn, spec: WritebackSpec, r: Relationship, df: pl.DataFrame) -> list[str]:
    errors = []
    for end in (r.start, r.end):
        if end.label not in spec.own_keys:
            continue
        wanted = list(dict.fromkeys(df[end.col].to_list()))
        have = {x["k"] for x in rows(conn, f"MATCH (n:{ident(end.label)}) WHERE n.{ident(end.key)} IN $keys "
                                           f"RETURN n.{ident(end.key)} AS k", {"keys": wanted})}
        missing = [k for k in wanted if k not in have]
        if missing:
            errors.append(f"{len(missing)} {end.label} keys in column {end.col!r} are not staged (for example "
                          f"{', '.join(map(str, missing[:5]))}); stage the {end.label} kind first")
    return errors


def _write_relationship(conn, spec: WritebackSpec, r: Relationship, df: pl.DataFrame) -> None:
    s, e = r.start, r.end
    pattern = f"(a:{ident(s.label)})-[x:{ident(r.type)}]->(b:{ident(e.label)})"
    ident_of = (lambda p, a, b: p.get(r.key)) if r.key else (lambda p, a, b: (a, b))  # noqa: E731
    old = {ident_of(x["p"], x["s"], x["e"]): x["p"] for x in rows(
        conn, f"MATCH {pattern} RETURN a.{ident(s.key)} AS s, b.{ident(e.key)} AS e, properties(x) AS p")}
    data = []
    for rec in df.to_dicts():
        props = _props(rec, {s.col, e.col})
        data.append({"s": rec[s.col], "e": rec[e.col], "key": rec[r.key] if r.key else None, "props": props})
    new = {ident_of(d["props"], d["s"], d["e"]): d["props"] for d in data}
    _keep_stamps(old, new, r.at_property)
    conn.execute(f"MATCH {pattern} DELETE x")  # the kind's links are the new table's
    find = {end.label: ("MATCH" if end.label in spec.own_keys else "MERGE") for end in (s, e)}
    merge = (f"MERGE (a)-[x:{ident(r.type)} {{{ident(r.key)}: r.key}}]->(b)" if r.key
             else f"MERGE (a)-[x:{ident(r.type)}]->(b)")
    _load(conn, f"UNWIND $rows AS r {find[s.label]} (a:{ident(s.label)} {{{ident(s.key)}: r.s}}) "
                f"{find[e.label]} (b:{ident(e.label)} {{{ident(e.key)}: r.e}}) {merge} SET x += r.props", data)
    _drop_bare(conn, spec)


def _parquet(run: WritebackRun, kind: str, df: pl.DataFrame, stamps: set[str]) -> None:
    """A copy of the table named by its content without its stamps, so the same table staged twice is one file."""
    run.paths.staged.mkdir(parents=True, exist_ok=True)
    digest = sha1_hex(canonical_json(df.drop([c for c in stamps if c in df.columns]).to_dicts()))[:10]
    path = run.paths.staged / f"{kind}-{digest}.parquet"
    if not path.exists():
        df.write_parquet(path)


def _stamps(p: Primitive) -> set[str]:
    if isinstance(p, PropertyTarget):
        return {p.at_property}
    if isinstance(p, OwnNode):
        return {CREATED_AT}
    return {p.at_property} if p.at_property else set()


def stage(run: WritebackRun, spec: WritebackSpec, kind: str, df: pl.DataFrame) -> int:
    """Write one table of `kind` into the push store, replacing what that kind staged before. Returns the rows staged.
    Raises `StagedError` naming every problem, before anything is written, when the table breaks its primitive."""
    p = _primitive(spec, kind)
    df = checked(run, spec, kind, df)
    conn = run.push_store()
    ensure_push_constraints(conn, spec)
    if isinstance(p, Relationship) and (errors := _missing_own_ends(conn, spec, p, df)):
        raise StagedError(errors)
    manifest = run.manifest
    before = manifest.status
    try:
        if isinstance(p, PropertyTarget):
            _write_target(conn, spec, p, df)
        elif isinstance(p, OwnNode):
            _write_node(conn, spec, p, df)
        else:
            _write_relationship(conn, spec, p, df)
    except Exception as e:
        manifest.fail("stage", f"{type(e).__name__}: {e}"[:500])
        run.save()
        raise
    _parquet(run, kind, df, _stamps(p))
    if manifest.step("stage").status is not StepStatus.DONE:
        manifest.start("stage")
    manifest.finish("stage", staged_counts(run, spec), note=f"last staged: {kind} ({df.height} rows)")
    # staging is not a step of the run's own work: the run keeps the status it had (a failed stage that now passes
    # is read from the steps)
    manifest.status = settled(manifest, before) if before is StepStatus.FAILED else before
    if ledger.invalidate(manifest):
        log.info("staged after a push stopped; the next push of %s starts over instead of resuming", run.id)
    run.save()
    log.info("staged %d %s rows in the push store of %s", df.height, kind, run.id)
    return df.height


def staged_counts(run: WritebackRun, spec: WritebackSpec) -> dict[str, int]:
    """kind -> what the push store holds of it: nodes carrying a target's run id, own nodes, links."""
    conn = run.push_store()

    def n(query: str) -> int:
        return rows(conn, query)[0]["n"]

    out = {}
    for kind, p in spec.kinds.items():
        if isinstance(p, PropertyTarget):
            out[kind] = n(f"MATCH (n:{ident(p.label)}) WHERE n.{ident(p.run_property)} IS NOT NULL RETURN count(n) AS n")
        elif isinstance(p, OwnNode):
            out[kind] = n(f"MATCH (n:{ident(p.label)}) RETURN count(n) AS n")
        else:
            out[kind] = n(f"MATCH (:{ident(p.start.label)})-[x:{ident(p.type)}]->(:{ident(p.end.label)}) "
                          "RETURN count(x) AS n")
    return out


__all__ = ["checked", "ensure_push_constraints", "relationship_key", "stage", "staged_counts"]
