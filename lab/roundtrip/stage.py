"""The way out, step one, the generic part (page 01, "Stage"; decisions 22 and 23): what the push store holds, the checks
on a results table, and the loading. A pack gives them its shapes and its columns; the fraud example's `stage` is in
`lab.packs.fraud.roundtrip.stage`.

Maps and lists that are not float lists become JSON strings, and lists of floats stay lists of floats. Timestamps are
UTC ISO-8601 strings only; any date or datetime value is refused, because `relate push` 1.0.1 fails with HTTP 400 on a
zoned datetime (decision 23). A NaN or infinite float is refused, because the Query API cannot carry it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import polars as pl

from lab.common.errors import InvalidStaged
from lab.common.ids import canonical_json, iso_utc
from lab.common.log import get_logger
from lab.common.store import RunLike
from lab.contracts.manifest import StepStatus
from lab.roundtrip import ledger
from lab.roundtrip.loader import load_rows

log = get_logger("roundtrip.stage")

FLOATS = (pl.Float32, pl.Float64)
INTS = (pl.Int8, pl.Int16, pl.Int32, pl.Int64, pl.UInt8, pl.UInt16, pl.UInt32, pl.UInt64)
TEXT = (pl.String, pl.Utf8)


class StagedError(InvalidStaged):
    """A table that breaks the staged-table contract. `errors` lists every way it does."""


# ---- what the push store holds ---------------------------------------------------------------------------------
@dataclass(frozen=True)
class NodeShape:
    label: str
    key: str


@dataclass(frozen=True)
class RelShape:
    type: str
    start: NodeShape
    end: NodeShape

    @property
    def entity(self) -> str:
        """The name `relate push` gives this relationship in its report: `(Alert)-[:ALERT_ON]->(Account)`."""
        return f"({self.start.label})-[:{self.type}]->({self.end.label})"


# ---- validation ------------------------------------------------------------------------------------------------
def _has_temporal(dtype: pl.DataType) -> bool:
    if dtype.is_temporal():
        return True
    if isinstance(dtype, pl.List | pl.Array):
        return _has_temporal(dtype.inner)
    if isinstance(dtype, pl.Struct):
        return any(_has_temporal(f.dtype) for f in dtype.fields)
    return False


def _find_temporal(value: Any) -> str | None:
    """The type name of a date, datetime, time or duration anywhere inside a Python value, else None."""
    import datetime as dt

    if isinstance(value, dt.datetime | dt.date | dt.time | dt.timedelta):
        return type(value).__name__
    if isinstance(value, dict):
        return next((t for v in value.values() if (t := _find_temporal(v))), None)
    if isinstance(value, list | tuple):
        return next((t for v in value if (t := _find_temporal(v))), None)
    return None


def _is_float_list(dtype: pl.DataType) -> bool:
    return isinstance(dtype, pl.List) and dtype.inner in FLOATS


def bad_floats(series: pl.Series) -> str | None:
    """Why a float column cannot be sent (NaN, infinity, a null inside a list), else None."""
    if series.dtype in FLOATS:
        if series.is_nan().any() or series.is_infinite().any():
            return "has NaN or infinite values, which the Query API cannot carry"
    elif _is_float_list(series.dtype):
        inner = series.list.eval(pl.element().is_nan() | pl.element().is_infinite() | pl.element().is_null())
        if inner.list.any().any():
            return "has a list with a NaN, infinite or null element"
    return None


def temporal_error(name: str, what: str) -> str:
    """The refusal for a column that holds dates or datetimes (decision 23)."""
    return (
        f"column {name!r} holds {what} values; timestamps must be UTC ISO-8601 strings, for example "
        "'2026-11-12T21:45:00Z' (decision 23: relate push fails with HTTP 400 on zoned datetimes)"
    )


def _to_json_column(series: pl.Series, errors: list[str]) -> pl.Series:
    """A column of maps, or of lists that are not float lists, becomes JSON strings. Dates inside are refused."""
    values = series.to_list()
    out: list[str | None] = []
    for v in values:
        if v is None:
            out.append(None)
            continue
        what = _find_temporal(v)
        if what:
            errors.append(temporal_error(series.name, what))
            return series
        out.append(canonical_json(v))
    return pl.Series(series.name, out, dtype=pl.String)


def _check_columns(df: pl.DataFrame, key: str, special: set[str], errors: list[str]) -> pl.DataFrame:
    """Dtype checks shared by alerts and communities. Returns the frame with maps turned into JSON strings."""
    for name in df.columns:
        if name == key or name in special:
            continue
        dtype = df.schema[name]
        if _has_temporal(dtype):
            errors.append(temporal_error(name, str(dtype)))
        elif dtype == pl.Object:
            df = df.with_columns(_to_json_column(df[name], errors))
        elif isinstance(dtype, pl.Struct) or (isinstance(dtype, pl.List) and not _is_float_list(dtype)):
            df = df.with_columns(_to_json_column(df[name], errors))
        elif dtype in FLOATS or _is_float_list(dtype):
            if why := bad_floats(df[name]):
                errors.append(f"column {name!r} {why}")
        elif dtype in INTS or dtype in TEXT or dtype == pl.Boolean or dtype == pl.Null:
            continue
        else:
            errors.append(
                f"column {name!r} has type {dtype}; use a number, string, boolean, list of floats, or a map or list "
                "(stored as JSON)"
            )
    return df


def fill(df: pl.DataFrame, name: str, value: str, errors: list[str], must_equal: bool) -> pl.DataFrame:
    """Add `name` with `value` when the frame does not give it; fill its nulls when it does."""
    if name not in df.columns:
        return df.with_columns(pl.lit(value, dtype=pl.String).alias(name))
    if df.schema[name] not in TEXT and df.schema[name] != pl.Null:
        errors.append(f"column {name!r} must be a string, not {df.schema[name]}")
        return df
    df = df.with_columns(pl.col(name).cast(pl.String).fill_null(value))
    if must_equal and (df[name] != value).any():
        errors.append(f"column {name!r} must be this run's id {value!r} or absent")
    return df


def _key_errors(df: pl.DataFrame, key: str) -> list[str]:
    if key not in df.columns:
        return [f"no key column {key!r}; columns are {df.columns}"]
    errors = []
    if df[key].null_count():
        errors.append(f"key column {key!r} has {df[key].null_count()} nulls")
    if df[key].n_unique() != df.height:
        errors.append(f"key column {key!r} has {df.height - df[key].n_unique()} duplicate keys")
    if df.schema[key] not in (*TEXT, *INTS):
        errors.append(f"key column {key!r} has type {df.schema[key]}; keys are strings or integers")
    return errors


def temporal_columns(df: pl.DataFrame) -> list[tuple[str, str]]:
    """Columns that hold a date or datetime: by dtype, or inside a Python-object column."""
    found = []
    for name, dtype in df.schema.items():
        if _has_temporal(dtype):
            found.append((name, str(dtype)))
        elif dtype == pl.Object and (what := _find_temporal(df[name].to_list())):
            found.append((name, what))
    return found


def prepare_lab_node(run: RunLike, df: pl.DataFrame, key: str, allowed: tuple[str, ...], required: tuple[str, ...],
                     special: set[str], kind: str) -> pl.DataFrame:
    """A table of one of the lab's own node kinds, checked: its key, its required and allowed columns, their types.
    `run_id` is filled with this run's id (and must be it when given), `created_at` with now. Raises `StagedError`."""
    errors = _key_errors(df, key)
    for name in required:
        if name not in df.columns:
            errors.append(f"a {kind} table needs a {name!r} column")
        elif df[name].null_count():
            errors.append(f"column {name!r} has {df[name].null_count()} nulls")
    for name in df.columns:
        if name != key and name not in allowed and name not in special:
            errors.append(f"column {name!r} is not an {kind} property; allowed: {sorted({*allowed, *special} - {key})}")
    if not errors:
        df = _check_columns(df, key, special, errors)
    if not errors:
        df = fill(df, "run_id", run.id, errors, must_equal=True)
        df = fill(df, "created_at", iso_utc(), errors, must_equal=False)
    if errors:
        raise StagedError(errors)
    return df


# ---- writing ---------------------------------------------------------------------------------------------------
def load_frame(conn, statement: str, frame: pl.DataFrame, make_rows, settings) -> int:
    """Run `statement` over the frame in slices, through the loader, which halves a batch the store refuses."""
    size = max(1, settings.load_start_rows)
    total = 0
    for part in frame.iter_slices(n_rows=size):
        data = make_rows(part)
        if not data:
            continue
        stats = load_rows(conn, statement, data, start=size)
        size, total = stats.size, total + stats.rows
    return total


def next_parquet(run: RunLike, kind: str):
    """The path for the next Parquet copy of a staged table of `kind`: `staged/<kind>-<n>.parquet`."""
    run.paths.staged.mkdir(parents=True, exist_ok=True)
    n = len(list(run.paths.staged.glob(f"{kind}-*.parquet"))) + 1
    return run.paths.staged / f"{kind}-{n}.parquet"


def record_stage(run: RunLike, counts: dict[str, int]) -> None:
    """Add to the manifest's `stage` counts, and drop a half-finished push's record: what landed was a different push."""
    step = run.manifest.step("stage")
    if step.status is not StepStatus.DONE:
        run.manifest.start("stage")
    total = {k: step.counts.get(k, 0) + n for k, n in counts.items()}
    run.manifest.finish("stage", total)
    if ledger.invalidate(run.manifest):
        log.info("staged after a push stopped; the next push starts over instead of resuming")
    run.save()
