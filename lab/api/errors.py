"""Errors the routes and the MCP tools both say the same way: a status and one plain sentence.

Routes answer `{"detail": "<sentence>"}` with the status. Tools raise the same sentence as a tool error. A run that
does not exist is 404, a run id of the wrong shape is 400, a run that is busy or not far enough along is 409, the
master graph or `relate` failing is 502, and anything unforeseen is 500 with the exception's type and message.
"""
from __future__ import annotations

from lab.common.log import get_logger

log = get_logger("api")


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


class BadRunId(ApiError):
    def __init__(self, detail: str):
        super().__init__(400, detail)


class NotFound(ApiError):
    def __init__(self, detail: str):
        super().__init__(404, detail)


class NotReady(ApiError):
    """The run exists but is busy, or has not got far enough for this."""

    def __init__(self, detail: str):
        super().__init__(409, detail)


def as_api_error(exc: Exception) -> ApiError:
    """The `ApiError` for anything a route or tool body can raise. Unforeseen exceptions are logged once.

    The lab's own exceptions and every pack's subclass one of the bases in `lab.common.errors`, so this maps the bases
    and imports no pack: `NotConfirmed` 400, `RunNotReady` (`NothingStaged`, a busy run, a step not run) 409,
    `InvalidStaged` 422, `UpstreamFailed` (Relate, a failed review or push, an unreadable master graph) 502.
    """
    from neo4j.exceptions import DriverError, Neo4jError

    from lab.common.errors import InvalidStaged, NotConfirmed, RunNotReady, UpstreamFailed

    if isinstance(exc, ApiError):
        return exc
    if isinstance(exc, NotConfirmed):
        return ApiError(400, str(exc))
    if isinstance(exc, RunNotReady):
        return ApiError(409, str(exc))
    if isinstance(exc, InvalidStaged):
        return ApiError(422, str(exc))
    if isinstance(exc, UpstreamFailed):
        return ApiError(502, str(exc))
    if isinstance(exc, Neo4jError | DriverError):
        return ApiError(502, f"the master graph said: {type(exc).__name__}: {str(exc)[:300]}")
    if isinstance(exc, FileNotFoundError) and str(exc).startswith("relate binary"):
        return ApiError(503, str(exc))
    if isinstance(exc, ValueError):
        return ApiError(422, str(exc)[:500])
    log.exception("unforeseen error in an API call")
    return ApiError(500, f"{type(exc).__name__}: {str(exc)[:400]}")
