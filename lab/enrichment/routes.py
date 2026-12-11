"""REST routes for General Enrichment (`/api/enrichment/*`)."""
from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI

from lab.api.errors import as_api_error
from lab.contracts.api import PushRequest, PushResult
from lab.enrichment import pipeline
from lab.enrichment import slice as enrich_slice
from lab.enrichment.contracts import (
    EnrichManifest,
    EnrichResults,
    EnrichReview,
    EnrichRunRequest,
    EnrichRunsList,
    EnrichRunStarted,
    EnrichSchemaInfo,
    EnrichSliceEstimate,
    EnrichSliceRequest,
)


def _guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(fn)
    def run(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            raise as_api_error(e) from e

    return run


def register(app: FastAPI) -> None:
    @app.get("/api/enrichment/schema", response_model=EnrichSchemaInfo, tags=["enrichment"])
    @_guarded
    def enrichment_schema() -> EnrichSchemaInfo:
        return enrich_slice.schema_info()

    @app.post("/api/enrichment/slice/estimate", response_model=EnrichSliceEstimate, tags=["enrichment"])
    @_guarded
    def enrichment_slice_estimate(body: EnrichSliceRequest) -> EnrichSliceEstimate:
        return enrich_slice.estimate(body)

    @app.get("/api/enrichment/runs", response_model=EnrichRunsList, tags=["enrichment"])
    @_guarded
    def enrichment_runs() -> EnrichRunsList:
        return pipeline.list_runs()

    @app.post("/api/enrichment/runs", response_model=EnrichRunStarted, tags=["enrichment"])
    @_guarded
    def enrichment_start(body: EnrichRunRequest) -> EnrichRunStarted:
        return pipeline.start_run(body)

    @app.get("/api/enrichment/runs/{run_id}", response_model=EnrichManifest, tags=["enrichment"])
    @_guarded
    def enrichment_status(run_id: str) -> EnrichManifest:
        return pipeline.status(run_id)

    @app.get("/api/enrichment/runs/{run_id}/results", response_model=EnrichResults, tags=["enrichment"])
    @_guarded
    def enrichment_results(run_id: str) -> EnrichResults:
        return pipeline.results(run_id)

    @app.get("/api/enrichment/runs/{run_id}/review", response_model=EnrichReview, tags=["enrichment"])
    @_guarded
    def enrichment_review(run_id: str) -> EnrichReview:
        return pipeline.review(run_id)

    @app.post("/api/enrichment/runs/{run_id}/push", response_model=PushResult, tags=["enrichment"])
    @_guarded
    def enrichment_push(run_id: str, body: PushRequest) -> PushResult:
        return pipeline.push(run_id, body.confirm)
