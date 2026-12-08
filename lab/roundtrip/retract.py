"""Retract, the generic part (page 01: "Push never deletes. Retractions go over Bolt"): the refusal every retract
shares. A pack's retract undoes its own run's writes and nothing else, over Bolt, and refuses unless `confirm is True`,
before it opens a connection. The fraud example's retract is in `lab.packs.fraud.roundtrip.retract`.
"""
from __future__ import annotations

from lab.roundtrip.push import PushNotConfirmed


class RetractNotConfirmed(PushNotConfirmed):
    """`retract` was called without `confirm=True`. Nothing was touched."""


__all__ = ["RetractNotConfirmed"]
