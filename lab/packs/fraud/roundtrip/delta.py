"""The fraud example's delta (page 01, "Review"): what a push would change on the master graph.

`relate push --dry-run` prints a plan, but its "created" column is the plan, not a diff against the remote. The delta
fills that gap by reading the master graph over Bolt, read transactions only:

- `new_alerts`, `new_communities`: staged keys that are not on the master graph yet (all of them, `key_batch` at a time);
- `score_changes`: for up to `delta_sample` accounts spread evenly over the sorted keys, the remote `risk_score` against
  the staged one, bucketed by the size of the change (`new` when the remote has no score);
- `missing_remote_keys`: sampled accounts the master graph does not have. A keyed merge would create them with only their
  `risk_*` properties, so this number deserves a look before a confirm;
- counts from the push store: accounts scored, vectors, dispositions; and a bytes estimate from a sample of staged rows.

Every number here is a count or an estimate over the push store and the sample. Nothing in it is measured against Aura yet
(to measure). The reads, the buckets and the sample are in `lab.roundtrip.delta`.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

import polars as pl

from lab.common.arrow import query_frame
from lab.common.batching import key_batches
from lab.common.errors import NothingStaged
from lab.common.store import rows
from lab.packs.fraud.contracts.api import Delta
from lab.packs.fraud.contracts.graph import (
    ALERT_KEY,
    ALERT_LABEL,
    COMMUNITY_KEY,
    COMMUNITY_LABEL,
    GraphMapping,
)
from lab.packs.fraud.roundtrip.stage import has_staged, push_store_counts
from lab.roundtrip.delta import (
    BUCKETS,
    NEW,
    DeltaError,
    bucket,
    master_session,
    missing_count,
    read_remote,
    sample_positions,
)
from lab.roundtrip.queries import ident
from lab.settings import get_settings

if TYPE_CHECKING:
    from lab.packs.fraud.run import Run


def _bytes_estimate(conn, mapping: GraphMapping, counts: dict[str, int], sample_rows: int) -> int:
    """Bytes a push would send: for each label, the staged row size averaged over `sample_rows` rows (the delta's own
    sample size), times the rows; each relationship row costs about two keys and a little framing."""
    total = 0.0
    key_bytes = 0.0
    for label, key, n in (
        (mapping.account_label, mapping.account_key, counts["accounts"]),
        (ALERT_LABEL, ALERT_KEY, counts["alerts"]),
        (COMMUNITY_LABEL, COMMUNITY_KEY, counts["communities"]),
    ):
        if not n:
            continue
        sample = rows(conn, f"MATCH (n:{ident(label)}) RETURN n.{ident(key)} AS k, properties(n) AS p LIMIT {max(1, sample_rows)}")
        sizes = [len(json.dumps({"key": {key: r["k"]}, "props": {k: v for k, v in r["p"].items() if k != key}},
                                separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8"))
                 for r in sample]
        avg = sum(sizes) / max(len(sizes), 1)
        total += (avg + 1) * n
        key_bytes = max(key_bytes, sum(len(str(r["k"])) + 6 for r in sample) / max(len(sample), 1))
    total += counts["relationships"] * (2 * key_bytes + 24)
    return int(total)


def compute(run: Run, *, session=None) -> Delta:
    """The delta for the run's push store against the master graph. Reads only.

    `session` is an open Bolt session, when the caller has one (the review shares its own); otherwise one is opened.
    Raises `NothingStaged` for an empty push store and `DeltaError` when the master graph cannot be read.
    """
    settings = get_settings()
    mapping = run.recipe.graph
    if not run.paths.push_store.exists():
        raise NothingStaged(f"nothing is staged for {run.id}: stage a results table first")
    conn = run.push_store()
    counts = push_store_counts(conn, mapping)
    if not has_staged(counts):
        raise NothingStaged(f"nothing is staged for {run.id}: stage a results table first")

    frame = query_frame(
        conn,
        f"MATCH (a:{ident(mapping.account_label)}) RETURN a.{ident(mapping.account_key)} AS key, "
        "a.risk_score AS score ORDER BY key",
    )
    sampled = frame.select(pl.all().gather(sample_positions(frame.height, settings.delta_sample)))
    alert_keys = [r["k"] for r in rows(conn, f"MATCH (n:{ident(ALERT_LABEL)}) RETURN n.{ident(ALERT_KEY)} AS k")]
    community_keys = [
        r["k"] for r in rows(conn, f"MATCH (n:{ident(COMMUNITY_LABEL)}) RETURN n.{ident(COMMUNITY_KEY)} AS k")
    ]
    bytes_estimate = _bytes_estimate(conn, mapping, counts, settings.delta_sample)

    changes = dict.fromkeys((NEW, *BUCKETS), 0)
    missing = 0
    with master_session(session, settings) as s:
        try:  # the driver connects on first use, so a refused or unauthorised master graph shows up here
            new_alerts = missing_count(s, ALERT_LABEL, ALERT_KEY, alert_keys, settings.key_batch)
            new_communities = missing_count(s, COMMUNITY_LABEL, COMMUNITY_KEY, community_keys, settings.key_batch)
            query = (
                f"UNWIND $keys AS k OPTIONAL MATCH (a:{ident(mapping.account_label)} {{{ident(mapping.account_key)}: k}}) "
                "RETURN k AS key, a IS NOT NULL AS found, a.risk_score AS score"
            )
            local = dict(zip(sampled["key"].to_list(), sampled["score"].to_list(), strict=True))
            for part in key_batches(list(local), settings.key_batch):
                for r in read_remote(s, query, keys=part):
                    mine = local[r["key"]]
                    if not r["found"]:
                        missing += 1
                    if mine is None:
                        continue
                    changes[NEW if r["score"] is None else bucket(float(mine) - float(r["score"]))] += 1
        except Exception as e:
            raise DeltaError(f"could not read the master graph over Bolt: {type(e).__name__}: {e}"[:400]) from e

    return Delta(
        new_alerts=new_alerts, new_communities=new_communities, accounts_scored=counts["accounts_scored"],
        score_changes=changes, missing_remote_keys=missing, sampled=sampled.height, vectors=counts["vectors"],
        dispositions=counts["dispositions"], bytes_estimate=bytes_estimate,
    )
