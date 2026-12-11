"""Unit tests for General Enrichment (`lab.enrichment`): algorithms, prefix safety, WritebackSpec, and REST routes."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lab.api.app import create_app
from lab.api.ops import LabState
from lab.api.relate_server import current_run_id, current_run_store
from lab.api.worker import Worker
from lab.enrichment.algorithms import run_algorithms
from lab.enrichment.contracts import ALL_ALGORITHMS, EnrichRunRequest, EnrichSliceRequest, check_prefix
from lab.enrichment.run import EnrichmentRun, writeback_spec


def test_prefix_validation():
    assert check_prefix("gds_") == "gds_"
    assert check_prefix("custom") == "custom_"
    with pytest.raises(ValueError):
        check_prefix("123bad_")
    with pytest.raises(ValueError):
        check_prefix("bad-prefix_")


def test_all_seven_algorithms_produce_clean_finite_outputs():
    nodes = [
        {"node_id": f"n{i}", "label": "Account", "key_prop": "account_id", "key_value": f"A{i}"}
        for i in range(8)
    ]
    # Two triangles linked by a bridge (n2-n3) plus an isolated pair (n6-n7)
    edges = [
        ("n0", "n1"), ("n1", "n2"), ("n2", "n0"),
        ("n2", "n3"),
        ("n3", "n4"), ("n4", "n5"), ("n5", "n3"),
        ("n6", "n7"),
    ]
    out = run_algorithms(nodes, edges, list(ALL_ALGORITHMS), embedding_dim=16, seed=42)
    assert out.communities_count is not None and out.communities_count >= 2
    assert out.components_count == 2
    assert out.max_pagerank is not None and out.max_pagerank > 0
    assert out.embedding_dim == 16
    assert out.nodes["n0"].triangles == 1
    assert out.nodes["n2"].betweenness is not None and out.nodes["n2"].betweenness > out.nodes["n0"].betweenness
    assert out.nodes["n0"].embedding is not None and len(out.nodes["n0"].embedding) == 16
    assert out.nodes["n6"].component == 1  # smaller component gets index 1


def test_dynamic_writeback_spec_and_push_confirmation_guard(data_dir):
    spec = writeback_spec({"Account": "account_id", "Device": "device_id"}, "gds_", ["pagerank", "louvain"], "cypher")
    assert spec.customer_keys == {"Account": "account_id", "Device": "device_id"}
    assert spec.master_constraints == (("EnrichmentRun", "run_id"),)

    req = EnrichRunRequest(
        slice=EnrichSliceRequest(mode="cypher", query="MATCH (a)-[r]->(b) RETURN a, r, b"),
        algorithms=["pagerank", "louvain"],
        prefix="gds_",
    )
    run = EnrichmentRun.create(req, data_dir=data_dir)
    app = create_app(state=LabState(worker=Worker()), supervise=False)
    client = TestClient(app, base_url="http://127.0.0.1")

    assert client.get("/api/enrichment/runs").status_code == 200
    assert client.get(f"/api/enrichment/runs/{run.id}").json()["pack"] == "enrichment"
    assert client.post(f"/api/enrichment/runs/{run.id}/push", json={"confirm": "yes"}).status_code == 422
    refused = client.post(f"/api/enrichment/runs/{run.id}/push", json={"confirm": False})
    assert refused.status_code == 400 and "Nothing was sent" in refused.json()["detail"]


def test_relate_server_picks_newest_pulled_enrichment_store(data_dir):
    req = EnrichRunRequest(
        slice=EnrichSliceRequest(mode="cypher", query="MATCH (a)-[r]->(b) RETURN a, r, b"),
        algorithms=["pagerank"],
        prefix="gds_",
    )
    enr = EnrichmentRun.create(req, data_dir=data_dir, run_id="run-20261211T150000Z-enrnew")
    enr.paths.store.mkdir()
    enr.manifest.finish("pull")
    enr.save()

    assert current_run_id(data_dir) == enr.id
    found = current_run_store(data_dir)
    assert found is not None and found[0] == enr.id and found[1] == enr.paths.store
