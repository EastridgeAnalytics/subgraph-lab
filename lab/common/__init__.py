"""Shared helpers (page 97, wave 0e). Every brief names the ones its track uses. A second way of doing what one of
these does is a review finding. The error bases are in `lab.common.errors`; a pack's own key rules are in its pack.
"""
from lab.common.arrow import arrow_to_polars, query_frame
from lab.common.batching import key_batches
from lab.common.ids import (
    canonical_json,
    content_hash,
    evidence_hash,
    group_key,
    iso_utc,
    run_id,
    sha1_hex,
)
from lab.common.log import get_logger
from lab.common.neo4j import master_rows, neo4j_driver, neo4j_session
from lab.common.numba_lock import NUMBA_LOCK
from lab.common.relate_cli import CliResult, RelateError, credentials_file, plaintext_flag, relate_cli
from lab.common.store import (
    RunLike,
    RunPaths,
    estimate_memory,
    list_runs,
    open_store,
    rows,
    run_paths,
)
from lab.settings import get_settings, reload_settings

__all__ = [
    "arrow_to_polars", "query_frame", "key_batches", "canonical_json", "content_hash", "evidence_hash", "group_key",
    "iso_utc", "run_id", "sha1_hex", "get_logger", "master_rows", "neo4j_driver", "neo4j_session", "NUMBA_LOCK",
    "CliResult", "RelateError", "credentials_file", "plaintext_flag", "relate_cli", "RunLike", "RunPaths",
    "estimate_memory", "list_runs", "open_store", "rows", "run_paths", "get_settings", "reload_settings",
]
