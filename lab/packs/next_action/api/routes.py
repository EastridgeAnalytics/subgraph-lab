"""The pack's REST routes (page 09, "Routes and tools"), added to the lab's app only when `LAB_PACKS` names `next_action`
(`LAB_PACKS=fraud,next_action`, decision 57). Every path is under `/api/next-action/`, so none can shadow a lab route. The director owns this file.
"""
from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any, Literal

from fastapi import FastAPI

from lab.api.errors import as_api_error
from lab.contracts.api import PushRequest, PushResult
from lab.packs.next_action.api import ops
from lab.packs.next_action.contracts.api import (
    NaConversationDetail,
    NaConversations,
    NaMapPoints,
    NaMapTree,
    NaSliceEstimate,
    NaSliceRequest,
    NextActionMapIn,
    NextActionMapOut,
    NextActionRecommendIn,
    NextActionRecommendOut,
    NextActionReview,
    NextActionRunIn,
    NextActionRunOut,
    NextActionRunsList,
)
from lab.packs.next_action.contracts.manifest import NextActionManifest


def _guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001 (the app answers an ApiError as {"detail": ...})
            raise as_api_error(e) from e

    return run


def register(app: FastAPI, state: Any) -> None:
    @app.post("/api/next-action/runs", response_model=NextActionRunOut, tags=["next-action"])
    @_guarded
    def next_action_run(body: NextActionRunIn) -> NextActionRunOut:
        return ops.start(state, body)

    @app.get("/api/next-action/runs/{run_id}", response_model=NextActionManifest, tags=["next-action"])
    @_guarded
    def next_action_status(run_id: str) -> NextActionManifest:
        return ops.status(run_id)

    @app.get("/api/next-action/runs/{run_id}/map", response_model=NextActionMapOut, tags=["next-action"])
    @_guarded
    def next_action_map(run_id: str) -> NextActionMapOut:
        return ops.map_out(NextActionMapIn(run_id=run_id))

    @app.post("/api/next-action/recommend", response_model=NextActionRecommendOut, tags=["next-action"])
    @_guarded
    def next_action_recommend(body: NextActionRecommendIn) -> NextActionRecommendOut:
        return ops.recommend(body)

    @app.get("/api/next-action/runs/{run_id}/review", response_model=NextActionReview, tags=["next-action"])
    @_guarded
    def next_action_review(run_id: str) -> NextActionReview:
        return ops.review(run_id)

    @app.post("/api/next-action/runs/{run_id}/push", response_model=PushResult, tags=["next-action"])
    @_guarded
    def next_action_push(run_id: str, body: PushRequest) -> PushResult:
        return ops.push(run_id, body.confirm)

    # The screen's reads (app/src/screens/NextAction.tsx): no tool, nothing written, never the master graph.
    @app.post("/api/next-action/slice/estimate", response_model=NaSliceEstimate, tags=["next-action"])
    @_guarded
    def next_action_slice_estimate(body: NaSliceRequest) -> NaSliceEstimate:
        return ops.slice_estimate(body)

    @app.get("/api/next-action/runs", response_model=NextActionRunsList, tags=["next-action"])
    @_guarded
    def next_action_runs() -> NextActionRunsList:
        return ops.runs_list()

    @app.get("/api/next-action/runs/{run_id}/map/points", response_model=NaMapPoints, tags=["next-action"])
    @_guarded
    def next_action_map_points(run_id: str) -> NaMapPoints:
        return ops.map_points(run_id)

    @app.get("/api/next-action/runs/{run_id}/map/tree", response_model=NaMapTree, tags=["next-action"])
    @_guarded
    def next_action_map_tree(run_id: str) -> NaMapTree:
        return ops.map_tree(run_id)

    @app.get("/api/next-action/runs/{run_id}/conversations", response_model=NaConversations, tags=["next-action"])
    @_guarded
    def next_action_conversations(run_id: str, split: Literal["test", "holdout"] = "test") -> NaConversations:
        return ops.conversations(run_id, split)

    @app.get("/api/next-action/runs/{run_id}/conversations/{conversation_id}", response_model=NaConversationDetail,
             tags=["next-action"])
    @_guarded
    def next_action_conversation(run_id: str, conversation_id: str) -> NaConversationDetail:
        return ops.conversation(run_id, conversation_id)
