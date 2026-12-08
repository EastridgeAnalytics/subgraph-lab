"""The fraud example's staged tables: the three kinds it stages, and the staged-table check with its `risk_` prefix
(the check itself is the core's, `lab.contracts.staged`)."""
from __future__ import annotations

from enum import StrEnum

import polars as pl

from lab.contracts.staged import staged_errors as table_errors
from lab.packs.fraud.contracts.graph import RISK_PREFIX


class StagedKind(StrEnum):
    ACCOUNT = "account"
    ALERT = "alert"
    COMMUNITY = "community"


def staged_errors(df: pl.DataFrame, key: str) -> list[str]:
    """Every way `df` breaks the staged-table contract, every column but the key starting with `risk_`. Empty means it
    is valid."""
    return table_errors(df, key, RISK_PREFIX)
