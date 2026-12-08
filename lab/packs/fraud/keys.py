"""The fraud example's keys (page 01): an alert's key, a community's key, and where community summaries are cached."""
from __future__ import annotations

from pathlib import Path

from lab.common.ids import group_key, sha1_hex
from lab.settings import get_settings


def alert_key(run: str, account_key: str, window: str) -> str:
    """sha1(run_id | account_id | window), page 01."""
    return sha1_hex(f"{run}|{account_key}|{window}")


def community_key(run: str, member_keys: list[str] | set[str]) -> str:
    """sha1(run_id | lowest member key), page 01. The same members in the same run always give the same key."""
    if not member_keys:
        raise ValueError("a community needs at least one member")
    return group_key(run, member_keys)


def summary_cache_path(data_dir: Path | None = None) -> Path:
    """Summaries are cached across runs on evidence hash plus model (page 05)."""
    return Path(data_dir or get_settings().data_dir) / "cache" / "summaries.jsonl"


__all__ = ["alert_key", "community_key", "summary_cache_path"]
