"""Unit tests for General Enrichment (`lab.enrichment`): algorithms, prefix safety, WritebackSpec, and REST routes."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from lab.api.app import create_app
from lab.api.ops import LabState
from lab.api.relate_server import current_run_id, current_run_store
from lab.api.worker import Worker
from lab.enrichment.algorithms import run_algorithms
from lab.enrichment.contracts import (
    ALL_ALGORITHMS,
    EnrichRunRequest,
    EnrichSliceRequest,
    check_prefix,
    check_weight_property,
)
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


def test_edge_weighted_pagerank_and_louvain_shift_scores_and_handle_unweighted_links():
    assert check_weight_property("amount") == "amount"
    assert check_weight_property("  ") is None
    assert check_weight_property(None) is None
    with pytest.raises(ValueError):
        check_weight_property("_internal")

    nodes = [
        {"node_id": f"n{i}", "label": "Account", "key_prop": "id", "key_value": f"acc_{i}"}
        for i in range(4)
    ]
    # n0 sends a heavy transfer (200 + 300 parallel) to n1 (which returns to n0), a tiny transfer (1.0) to n2,
    # and an unweighted link (None -> 1.0) to n3; n2 and n3 share a heavy loop.
    unweighted_edges = [("n0", "n1"), ("n1", "n0"), ("n0", "n2"), ("n0", "n3"), ("n2", "n3"), ("n3", "n2")]
    weighted_edges = [
        ("n0", "n1", 200.0),
        ("n0", "n1", 300.0),
        ("n1", "n0", 400.0),
        ("n0", "n2", 1.0),
        ("n0", "n3", None),
        ("n2", "n3", 400.0),
        ("n3", "n2", 400.0),
    ]
    unw = run_algorithms(nodes, unweighted_edges, ["pagerank", "louvain"], seed=42)
    wgt = run_algorithms(nodes, weighted_edges, ["pagerank", "louvain"], weight_property="amount", seed=42)

    assert wgt.weight_property == "amount"
    # Unweighted: n2 and n3 trap 2/3 of n0's outflow between themselves, so PR(n2) > PR(n1)
    assert unw.nodes["n2"].pagerank > unw.nodes["n1"].pagerank
    # Weighted: 500.0/502.0 of n0's outflow cycles through n1 <-> n0, lifting PR(n1) above PR(n2)
    assert wgt.nodes["n1"].pagerank > unw.nodes["n1"].pagerank
    # Heavy edges (n0-n1 = 900 undirected, n2-n3 = 800 undirected) split Louvain into {n0, n1} and {n2, n3}
    assert wgt.nodes["n0"].community == wgt.nodes["n1"].community
    assert wgt.nodes["n2"].community == wgt.nodes["n3"].community
    assert wgt.nodes["n0"].community != wgt.nodes["n2"].community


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
