"""The staged results table: one format in.

A table with a key column, plus columns that start with the pack's prefix (the fraud example's is `risk_`). Anything
that can produce it can reach the master graph. Each pack names its own staged kinds (the fraud example's in
`lab.packs.fraud.contracts.staged`).
"""
from __future__ import annotations

import polars as pl

_ALLOWED = (pl.Float64, pl.Float32, pl.Int64, pl.Int32, pl.Utf8, pl.String, pl.Boolean)


def staged_errors(df: pl.DataFrame, key: str, prefix: str) -> list[str]:
    """Every way `df` breaks the staged-table contract. Empty means it is valid.

    The key column must exist, be non-null and unique. Every other column starts with `prefix` and holds a float,
    an integer, a string, a boolean, or a list of floats. Timestamps are strings (decision 23).
    """
    errors: list[str] = []
    if key not in df.columns:
        return [f"no key column {key!r}; columns are {df.columns}"]
    if df[key].null_count():
        errors.append(f"key column {key!r} has {df[key].null_count()} nulls")
    if df[key].n_unique() != df.height:
        errors.append(f"key column {key!r} has {df.height - df[key].n_unique()} duplicate keys")
    for name, dtype in df.schema.items():
        if name == key:
            continue
        if not name.startswith(prefix):
            errors.append(f"column {name!r} does not start with {prefix!r}")
            continue
        ok = dtype in _ALLOWED or (isinstance(dtype, pl.List) and dtype.inner in (pl.Float64, pl.Float32))
        if not ok:
            errors.append(f"column {name!r} has type {dtype}; use a number, string, boolean or list of floats")
    return errors
