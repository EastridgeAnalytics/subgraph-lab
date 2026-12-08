"""Common random numbers (page 09, "Replay"): every draw is a hash of its parts, never a stream.

`draw(seed, step, action, purpose)` is the same number under any policy, in any order, on any machine. That is what
lets two policies be compared conversation by conversation: where they take the same action at the same step, the
customer reacts the same way (decision 62).
"""
from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import TypeVar

T = TypeVar("T")


def draw(*parts: object) -> float:
    """A uniform number in [0, 1) from the parts. Same parts, same number."""
    digest = hashlib.blake2b("|".join(map(str, parts)).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2**64


def pick[T](items: Sequence[T], *parts: object) -> T:
    """One of `items`, uniformly, from the parts."""
    if not items:
        raise ValueError("pick needs at least one item")
    return items[min(int(draw(*parts) * len(items)), len(items) - 1)]


def weighted[T](pairs: Sequence[tuple[T, float]], *parts: object) -> T:
    """One item of `(item, weight)` pairs, with probability proportional to its weight."""
    total = sum(w for _, w in pairs)
    if total <= 0:
        raise ValueError("weighted needs a positive total weight")
    u, acc = draw(*parts) * total, 0.0
    for item, w in pairs:
        acc += w
        if u < acc:
            return item
    return pairs[-1][0]


def integer(lo: int, hi: int, *parts: object) -> int:
    """An integer in [lo, hi], uniformly."""
    return lo + min(int(draw(*parts) * (hi - lo + 1)), hi - lo)


def sub_seed(*parts: object) -> int:
    """A 31-bit seed from the parts, for a scenario's own draws."""
    return int(draw(*parts) * 2**31)
