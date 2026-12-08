"""Constraints and indexes in a Relate store, the generic part: a uniqueness constraint, and what the store has.

Relate 1.0.1 takes `IF NOT EXISTS` on these, so calling twice changes nothing. A pack creates its own search indexes
after every pull, whichever route filled the store; the fraud example's four (decision 29) are in
`lab.packs.fraud.roundtrip.indexes`.
"""
from __future__ import annotations

from lab.common.store import rows
from lab.roundtrip.queries import ident


def unique_constraint(label: str, key: str) -> str:
    return f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{ident(label)}) REQUIRE n.{ident(key)} IS UNIQUE"


def constraint_count(conn) -> int:
    """How many constraints the store has."""
    return len(rows(conn, "SHOW CONSTRAINTS"))


def existing_indexes(conn) -> set[str]:
    return {r["name"] for r in rows(conn, "SHOW INDEXES")}
