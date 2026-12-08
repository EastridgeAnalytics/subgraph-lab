"""Wave 0d: the core's contracts load, validate, and match their exported JSON schemas. The fraud example's are in
tests/fraud/test_contracts.py."""
from __future__ import annotations

import polars as pl

from lab.contracts import RunManifest, staged_errors
from lab.contracts.manifest import Route, StepStatus
from tools.export_schemas import OUT, render


def test_schemas_on_disk_match_the_models():
    rendered = render()
    on_disk = {p.name: p.read_text(encoding="utf-8") for p in OUT.glob("*.json")}
    assert set(on_disk) == set(rendered), "run `uv run python tools/export_schemas.py`"
    stale = [n for n, text in rendered.items() if on_disk[n] != text]
    assert not stale, f"schemas out of date: {stale}; a contract change is a decision on 08"


def test_staged_table_contract():
    ok = pl.DataFrame({"account_id": ["A1", "A2"], "risk_score": [0.1, 0.9],
                       "risk_embedding": [[0.1, 0.2], [0.3, 0.4]], "risk_at": ["2026-11-12T10:00:00Z"] * 2})
    assert staged_errors(ok, "account_id", "risk_") == []
    bad = pl.DataFrame({"account_id": ["A1", "A1"], "score": [0.1, 0.2]})
    errs = staged_errors(bad, "account_id", "risk_")
    assert any("duplicate" in e for e in errs) and any("risk_" in e for e in errs)
    assert staged_errors(ok, "nope", "risk_")


def test_manifest_records_steps_and_fallbacks(tmp_path):
    m = RunManifest(run_id="r1", recipe_hash="h")
    m.start("pull")
    m.fallback("pull", Route.BOLT, "Query API unreachable")
    m.finish("pull", {"nodes": 5})
    m.save(tmp_path / "m.json")
    back = RunManifest.load(tmp_path / "m.json")
    assert back.step("pull").status == StepStatus.DONE and back.step("pull").counts == {"nodes": 5}
    assert back.routes["pull"] == Route.BOLT and back.fallbacks[0].reason
