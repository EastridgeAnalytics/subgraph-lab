"""The delta, the generic part (page 01, "Review"): read the master graph over Bolt, in read transactions only, to say
what a push would change. A pack decides what to count; the fraud example's `compute` is in
`lab.packs.fraud.roundtrip.delta`.

`relate push --dry-run` prints a plan, but its "created" column is the plan, not a diff against the remote. The reads
here fill that gap: which staged keys the master graph lacks (`missing_on_master`), a sample spread evenly over sorted
keys (`sample_positions`), and the bucket of a score's move (`bucket`).
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np

from lab.common.batching import key_batches
from lab.common.errors import UpstreamFailed
from lab.common.log import get_logger
from lab.common.neo4j import neo4j_session
from lab.roundtrip.queries import ident

log = get_logger("roundtrip.delta")

NEW = "new"
BUCKETS = ("0.0-0.1", "0.1-0.2", "0.2-0.5", "0.5-1.0")  # the size of a score's move; lower edge in, upper edge out


class DeltaError(UpstreamFailed):
    """The master graph could not be read over Bolt, so there is no delta to show."""


def bucket(change: float) -> str:
    """The bucket for a score that moved by `change`. Rounded so that 0.7 against 0.6 is a 0.1 move, not 0.0999..."""
    d = round(abs(change), 9)
    if d < 0.1:
        return BUCKETS[0]
    if d < 0.2:
        return BUCKETS[1]
    if d < 0.5:
        return BUCKETS[2]
    return BUCKETS[3]


def sample_positions(n: int, sample: int) -> list[int]:
    """Up to `sample` row numbers spread evenly over `n` sorted rows, the same ones every time."""
    if n <= sample:
        return list(range(n))
    return sorted({int(i) for i in np.linspace(0, n - 1, num=sample).round()})


@contextmanager
def master_session(session, settings) -> Iterator[Any]:
    """The caller's open Bolt session when it has one, else a new one for this block."""
    if session is not None:
        yield session
    else:
        with neo4j_session(settings) as s:
            yield s


def read_remote(session, query: str, **params) -> list[dict]:
    """A read transaction: the driver refuses a write in it, so the delta cannot change the master graph."""

    def work(tx):
        return [r.data() for r in tx.run(query, **params)]

    return session.execute_read(work)


def missing_on_master(session, label: str, key: str, keys: list, batch: int) -> list:
    """The keys in `keys` that no node labelled `label` has on the master graph, in their given order."""
    found: set = set()
    query = f"MATCH (n:{ident(label)}) WHERE n.{ident(key)} IN $keys RETURN n.{ident(key)} AS k"
    for part in key_batches(keys, batch):
        found.update(r["k"] for r in read_remote(session, query, keys=part))
    return [k for k in keys if k not in found]


def missing_count(session, label: str, key: str, keys: list, batch: int) -> int:
    """How many of `keys` no node labelled `label` has on the master graph."""
    return len(missing_on_master(session, label, key, keys, batch))
