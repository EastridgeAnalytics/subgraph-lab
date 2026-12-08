"""`LAB_PACKS` (decision 57): by default the fraud example alone, exactly as before, nine tools and no next-action route,
and an empty or blank `LAB_PACKS` means the same default;
with `fraud,next_action` the pack's six tools and its eleven routes appear, and the review of a run with nothing staged answers
409 "map the run first", never a 500. With the fraud example off, the core stands alone: its seven routes and only the
next-action pack's tools."""
from __future__ import annotations

import asyncio
import socket
import threading
import time
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi.testclient import TestClient
from mcp import Client

from lab.api.app import create_app
from lab.api.ops import LabState
from lab.api.worker import Worker
from lab.contracts.api import ROUTES as CORE_ROUTES
from lab.packs import enabled
from lab.packs.fraud.contracts.api import ROUTES as FRAUD_ROUTES
from lab.packs.fraud.contracts.tools import TOOLS
from lab.packs.next_action.contracts.api import NEXT_ACTION_ROUTES, NEXT_ACTION_TOOLS
from lab.packs.next_action.contracts.manifest import NextActionRunSpec
from lab.packs.next_action.run import NextActionRun
from lab.settings import reload_settings

LOCAL = "http://127.0.0.1"


@pytest.fixture
def packs(monkeypatch, data_dir):
    def set_to(value: str | None):
        if value is None:
            monkeypatch.delenv("LAB_PACKS", raising=False)
        else:
            monkeypatch.setenv("LAB_PACKS", value)
        reload_settings()

    yield set_to
    monkeypatch.delenv("LAB_PACKS", raising=False)
    reload_settings()


def serve(app):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    end = time.monotonic() + 20
    while not server.started and time.monotonic() < end:
        time.sleep(0.05)
    return SimpleNamespace(url=f"http://127.0.0.1:{port}/mcp", server=server, thread=thread)


def tools_of(app) -> tuple[set[str], object]:
    served = serve(app)
    try:
        async def go():
            async with Client(served.url) as client:
                listed = (await client.list_tools()).tools
                err = None
                if "next_action_preview_push" in {t.name for t in listed}:
                    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir="unused"))
                    err = await client.call_tool("next_action_preview_push", {"run_id": run.id})
                return {t.name for t in listed}, err

        return asyncio.run(go())
    finally:
        served.server.should_exit = True
        served.thread.join(15)


def api_paths(app) -> set[str]:
    return {getattr(r, "path", "") for r in app.routes}


def test_by_default_the_fraud_example_alone_nine_tools_and_no_next_action_route(packs):
    packs(None)
    assert enabled() == ["fraud"]
    app = create_app(state=LabState(worker=Worker()), supervise=False)
    assert not any(p.startswith("/api/next-action") for p in api_paths(app))
    names, _ = tools_of(app)
    assert names == set(TOOLS) and len(names) == 9


@pytest.mark.parametrize("value", ["", "   ", " , "], ids=["empty", "blank", "commas"])
def test_an_empty_or_blank_lab_packs_means_the_default_fraud_example(packs, value):
    """A `.env` copied from an older `.env.example` holds `LAB_PACKS=`: it means the default, the fraud example alone,
    with its nine tools and its routes, exactly as unset."""
    packs(None)
    unset = create_app(state=LabState(worker=Worker()), supervise=False)
    packs(value)
    assert enabled() == ["fraud"] and reload_settings().packs == "fraud"
    app = create_app(state=LabState(worker=Worker()), supervise=False)
    assert [getattr(r, "path", "") for r in app.routes] == [getattr(r, "path", "") for r in unset.routes]
    assert {p for _, p, _, _ in FRAUD_ROUTES} <= api_paths(app)
    assert not any(p.startswith("/api/next-action") for p in api_paths(app))
    names, _ = tools_of(app)
    assert names == set(TOOLS) and len(names) == 9


def test_a_dot_env_with_an_empty_lab_packs_line_means_fraud(tmp_path, monkeypatch):
    from lab.settings import Settings

    monkeypatch.delenv("LAB_PACKS", raising=False)
    env = tmp_path / ".env"
    env.write_text("LAB_PACKS=\n", encoding="utf-8")
    assert Settings(_env_file=env).pack_names == ["fraud"]
    env.write_text("LAB_PACKS=fraud,next_action\n", encoding="utf-8")
    assert Settings(_env_file=env).pack_names == ["fraud", "next_action"]
    env.write_text("LAB_PACKS=next_action\n", encoding="utf-8")
    assert Settings(_env_file=env).pack_names == ["next_action"]


def test_the_shipped_env_example_turns_the_fraud_example_on(monkeypatch):
    from pathlib import Path

    from lab.settings import Settings

    monkeypatch.delenv("LAB_PACKS", raising=False)
    example = Path(__file__).resolve().parents[2] / ".env.example"
    assert Settings(_env_file=example).pack_names == ["fraud"]


def test_on_the_packs_tools_and_routes_appear(packs):
    packs("fraud,next_action")
    app = create_app(state=LabState(worker=Worker()), supervise=False)
    paths = api_paths(app)
    assert {p for _, p, _, _ in NEXT_ACTION_ROUTES} <= paths
    names, err = tools_of(app)
    assert names == set(TOOLS) | set(NEXT_ACTION_TOOLS) and len(names) == 15
    assert err.is_error and "nothing is staged" in " ".join(b.text for b in err.content)


def test_on_the_review_of_an_empty_run_says_map_it_first(packs):
    packs("fraud,next_action")
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir="unused"))
    c = TestClient(create_app(state=LabState(worker=Worker()), supervise=False), base_url=LOCAL)
    assert c.get(f"/api/next-action/runs/{run.id}").json()["pack"] == "next_action"
    r = c.get(f"/api/next-action/runs/{run.id}/review")
    assert r.status_code == 409 and "nothing is staged" in r.json()["detail"] and "map the run first" in r.json()["detail"]
    assert c.post(f"/api/next-action/runs/{run.id}/push", json={"confirm": "yes"}).status_code == 422  # decision 50
    refused = c.post(f"/api/next-action/runs/{run.id}/push", json={"confirm": False})
    assert refused.status_code == 400 and "Nothing was sent" in refused.json()["detail"]
    assert c.get("/api/next-action/runs/run-20261112T214500Z-1a2b3c").status_code == 404
    assert c.get("/api/runs").json()["runs"] == []  # a pack run is never one of the lab's


def test_an_unknown_pack_is_refused(packs):
    packs("fraud,next_action,nope")
    with pytest.raises(ValueError, match="nope"):
        create_app(state=LabState(worker=Worker()), supervise=False)


def test_with_the_fraud_example_off_the_core_stands_alone(packs):
    packs("next_action")
    app = create_app(state=LabState(worker=Worker()), supervise=False)
    paths = api_paths(app)
    assert {p for _, p, _, _ in CORE_ROUTES} <= paths and {p for _, p, _, _ in NEXT_ACTION_ROUTES} <= paths
    assert not {p for _, p, _, _ in FRAUD_ROUTES} - {p for _, p, _, _ in CORE_ROUTES} & paths
    names, _ = tools_of(app)
    assert names == set(NEXT_ACTION_TOOLS)
    c = TestClient(app, base_url=LOCAL)
    assert c.get("/api/health").status_code == 200 and c.get("/api/runs").json()["runs"] == []
    r = c.post("/api/runs/run-20261112T214500Z-1a2b3c/resume")
    assert r.status_code == 409 and "add fraud to LAB_PACKS" in r.json()["detail"]
