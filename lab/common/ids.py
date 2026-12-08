"""Run ids, keys and hashes. Every key the lab writes is built from these; a pack's own key rules (the fraud example's
`alert_key` and `community_key` in `lab.packs.fraud.keys`) call them."""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import UTC, datetime
from typing import Any


def run_id(now: datetime | None = None, suffix: str | None = None) -> str:
    """run-20261112T214500Z-1a2b3c. Sortable by time; the suffix keeps two runs in one second apart."""
    now = now or datetime.now(UTC)
    return f"run-{now.strftime('%Y%m%dT%H%M%SZ')}-{suffix or secrets.token_hex(3)}"


def sha1_hex(text: str) -> str:
    """The hex SHA-1 of `text` as UTF-8: the hash behind every key the lab writes."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def group_key(run_id: str, member_keys: list[str] | set[str]) -> str:
    """sha1(run_id | lowest member key), page 01: the key of a group of nodes found in one run (a community, a
    cluster). The same members in the same run always give the same key."""
    if not member_keys:
        raise ValueError("a group needs at least one member")
    return sha1_hex(f"{run_id}|{min(member_keys)}")


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def evidence_hash(obj: Any) -> str:
    """SHA-256 of the canonical JSON. Two evidence objects with the same content have the same hash."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def content_hash(obj: Any, length: int = 16) -> str:
    """A short SHA-256 for recipes, factor files and model weights."""
    data = obj if isinstance(obj, bytes) else canonical_json(obj).encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:length]


def iso_utc(dt: datetime | None = None) -> str:
    """UTC ISO-8601 with a Z, the only timestamp form the push store carries (decision 23)."""
    dt = dt or datetime.now(UTC)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
