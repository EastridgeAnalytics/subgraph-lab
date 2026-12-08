"""The core's error bases: what went wrong, said once, so the routes and the MCP tools answer every pack the same way.

Each base carries a meaning, and `lab.api.errors.as_api_error` maps the base to one HTTP status. A pack's exception
subclasses the base that says what it means, so the API layer never imports a pack.

| Base | Meaning | Status |
|---|---|---|
| `NotConfirmed` | a write to the master graph (a push or a retract) was asked for without a person's confirm; nothing was touched | 400 |
| `RunNotReady` | the run is busy, or not far enough along for this: no usable store, a step not run, a slice over its cap | 409 |
| `NothingStaged` | there is nothing in the push store to review or push (a `RunNotReady`) | 409 |
| `InvalidStaged` | a results table breaks its staged-table contract; `errors` lists every way it does | 422 |
| `UpstreamFailed` | Relate or the master graph failed, or could not be read | 502 |

When an exception is two of these, the first row that matches wins, in this order.
"""
from __future__ import annotations


class NotConfirmed(RuntimeError):
    """A push or a retract was asked for without a person's confirm. Nothing was touched (400)."""


class RunNotReady(RuntimeError):
    """The run is busy, or has not got far enough for this (409)."""


class NothingStaged(RunNotReady):
    """There is nothing in the push store to review or push (409)."""


class InvalidStaged(ValueError):
    """A table that breaks the staged-table contract. `errors` lists every way it does (422)."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("staged table rejected: " + "; ".join(errors))


class UpstreamFailed(RuntimeError):
    """Relate or the master graph failed, or could not be read (502)."""


__all__ = ["InvalidStaged", "NotConfirmed", "NothingStaged", "RunNotReady", "UpstreamFailed"]
