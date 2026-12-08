"""The fraud example's REST routes (page 06), every row of `lab.packs.fraud.contracts.api.ROUTES`. `lab.packs` hands them
to the app as the default pack's: those on the lab as a whole before the core's run routes, those on one run after them,
the order the lab has always listed them in.

Errors come back as JSON `{"detail": ...}` through the core's `guarded`. A run id is checked before it touches a path
(400 for the wrong shape, 404 for no such run). Routes are plain `def`s, so FastAPI runs each in its thread pool; the
slow ones (estimate, review, push) do not hold up the others.
"""
from __future__ import annotations

from typing import Any

from fastapi import Query

from lab.api import ops as core_ops
from lab.api.app import guarded
from lab.contracts.api import PushRequest, PushResult, RunStarted, ShowCode
from lab.packs.fraud.api import ops, results
from lab.packs.fraud.contracts.api import (
    AccountsPage,
    CommunitiesPage,
    CommunityDetail,
    DispositionRequest,
    DispositionResult,
    ModelsList,
    Review,
    RunRequest,
    SliceEstimate,
    SliceRequest,
    SourceFile,
    Timeline,
)


def register(app: Any, state: Any) -> None:
    """Add the routes to `app`: the FastAPI app or an `APIRouter`."""

    # ---- the slice and the models ----------------------------------------------------------------------------
    @app.post("/api/slice/estimate", response_model=SliceEstimate)
    @guarded
    def slice_estimate(body: SliceRequest) -> SliceEstimate:
        return ops.slice_estimate(state, body)

    @app.post("/api/slice/run", response_model=RunStarted)
    @guarded
    def slice_run(body: SliceRequest) -> RunStarted:
        return ops.slice_run(state, body)

    @app.get("/api/models", response_model=ModelsList)
    @guarded
    def models() -> ModelsList:
        return results.models_list()

    @app.get("/api/models/{name}/source", response_model=SourceFile)
    @guarded
    def model_source(name: str) -> SourceFile:
        return results.source_file(name)

    # ---- runs --------------------------------------------------------------------------------------------------
    @app.post("/api/runs", response_model=RunStarted)
    @guarded
    def start_run(body: RunRequest) -> RunStarted:
        return ops.start_run(state, body.recipe)

    # ---- results -----------------------------------------------------------------------------------------------
    @app.get("/api/runs/{run_id}/results/accounts", response_model=AccountsPage)
    @guarded
    def accounts(run_id: str, limit: int = Query(results.DEFAULT_LIMIT, ge=1, le=results.MAX_LIMIT),
                 offset: int = Query(0, ge=0)) -> AccountsPage:
        return results.accounts_page(core_ops.view_run(run_id), limit, offset)

    @app.get("/api/runs/{run_id}/results/communities", response_model=CommunitiesPage)
    @guarded
    def communities(run_id: str, limit: int = Query(results.DEFAULT_LIMIT, ge=1, le=results.MAX_LIMIT),
                    offset: int = Query(0, ge=0)) -> CommunitiesPage:
        return results.communities_page(core_ops.view_run(run_id), limit, offset)

    @app.get("/api/runs/{run_id}/results/community/{key}", response_model=CommunityDetail)
    @guarded
    def community(run_id: str, key: str) -> CommunityDetail:
        return results.community_detail(core_ops.view_run(run_id), key)

    # ---- review, push, decisions -----------------------------------------------------------------------------
    @app.get("/api/runs/{run_id}/review", response_model=Review)
    @guarded
    def review(run_id: str) -> Review:
        return ops.review(state, run_id)

    @app.post("/api/runs/{run_id}/push", response_model=PushResult)
    @guarded
    def push(run_id: str, body: PushRequest) -> PushResult:
        return core_ops.push(state, run_id, body.confirm)

    @app.post("/api/runs/{run_id}/dispositions", response_model=DispositionResult)
    @guarded
    def dispositions(run_id: str, body: DispositionRequest) -> DispositionResult:
        return ops.disposition(state, run_id, body)

    # ---- timeline and code -----------------------------------------------------------------------------------
    @app.get("/api/runs/{run_id}/timeline", response_model=Timeline)
    @guarded
    def timeline(run_id: str, as_of: str | None = None) -> Timeline:
        return results.timeline(core_ops.view_run(run_id), as_of)

    @app.get("/api/runs/{run_id}/code", response_model=ShowCode)
    @guarded
    def code(run_id: str) -> ShowCode:
        return results.show_code(core_ops.view_run(run_id))
