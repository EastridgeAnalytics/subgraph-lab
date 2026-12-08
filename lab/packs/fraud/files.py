"""Where the fraud example's factor file and policy file are (page 04): `LAB_FACTORS_FILE` and `LAB_POLICY_FILE` when
they are set, else the shipped ones in `factors/` beside this file, wherever the lab is started from."""
from __future__ import annotations

from pathlib import Path

from lab.settings import Settings, get_settings

FACTORS_DIR = Path(__file__).resolve().parent / "factors"


def factors_file(settings: Settings | None = None) -> Path:
    """`LAB_FACTORS_FILE`, else `lab/packs/fraud/factors/factors.yaml`."""
    return (settings or get_settings()).factors_file or FACTORS_DIR / "factors.yaml"


def policy_file(settings: Settings | None = None) -> Path:
    """`LAB_POLICY_FILE`, else `lab/packs/fraud/factors/policy.yaml`."""
    return (settings or get_settings()).policy_file or FACTORS_DIR / "policy.yaml"
