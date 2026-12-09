"""The LPFormer example (page 03) on the fixture graph, the size cap it checks first, the numba lock its PageRank
runs under, and the `lpformer` model factor it feeds through the pipeline's models step (page 04).

The fixture has 200 accounts that pay random others, two planted rings (R1, R2) and a look-alike family (L1). These
tests check the contract and the wiring on a 38-account slice of it, not accuracy. `test_the_model_learns_groups`
is the one check that training learns anything at all, on a hand-made graph, because the fixture cannot show it.
"""
from __future__ import annotations

import ast
import inspect
import json
import math
import random
import runpy
import shutil
import threading
import time
from pathlib import Path

import polars as pl
import pytest
import torch
from torch_geometric.nn.models import LPFormer

import lab
from examples.lpformer import example, run_model
from lab.common import NUMBA_LOCK
from lab.common.store import rows
from lab.contracts.manifest import StepStatus
from lab.packs.fraud.contracts.recipe import Recipe
from lab.packs.fraud.pipeline import _models
from lab.packs.fraud.run import Run
from lab.packs.fraud.scoring import run_factors
from lab.settings import get_settings, reload_settings
from tests.fraud.fixtures.make_fixture import L1, R1, R2

REPO = Path(__file__).resolve().parents[2]
SCHEMA = {"key": pl.Utf8, "score": pl.Float64, "evidence": pl.Utf8}
SLICE = list(dict.fromkeys(R1 + R2 + [f"A{i:04d}" for i in range(1, 31)]))  # 38 accounts, as a search slice would be


def model_file(run) -> pl.DataFrame:
    return pl.read_parquet(run.paths.artifacts / "models" / "lpformer.parquet")


def candidates(run, keys) -> torch.Tensor:
    """The pairs `run_model` scores on the slice `keys`."""
    g = run.to_pyg(keys=keys)
    return example.two_hop_pairs(g.data.edge_index, g.data.num_nodes, len(g.account_index), get_settings().shared_max)


def write_slice(run) -> None:
    """What `lab.packs.fraud.slice.search` leaves behind, and `current_slice(run)` reads."""
    (run.paths.artifacts / "slice.json").write_text(
        json.dumps({"estimate": {"over_cap": False}, "keys": SLICE}), encoding="utf-8")


@pytest.fixture(scope="module")
def trained(fixture_store_path, tmp_path_factory):
    """A run on the fixture store with the example run on the slice, once for the module: (run, rows, seconds)."""
    run = Run.create(Recipe(factors_file=str(REPO / "lab" / "packs" / "fraud" / "factors" / "factors.yaml")),
                     data_dir=tmp_path_factory.mktemp("lpformer_data"))
    shutil.copytree(fixture_store_path, run.paths.store)
    started = time.perf_counter()
    count = run_model(run, SLICE)
    seconds = time.perf_counter() - started
    yield run, count, seconds
    run.close()


@pytest.fixture
def one_thread():
    """What `run_model` does around training, for a test that calls `link_logits` itself."""
    threads = torch.get_num_threads()
    torch.set_num_threads(1)
    yield
    torch.set_num_threads(threads)


@pytest.fixture
def one_epoch(monkeypatch):
    """The tests that train again do it for one epoch: they check wiring and determinism, not learning."""
    monkeypatch.setattr(example, "EPOCHS", 1)


@pytest.fixture
def restore_settings(monkeypatch):
    """Settings a test sets through the environment are forgotten when it ends."""
    yield monkeypatch
    monkeypatch.undo()
    reload_settings()


def groups(n_groups: int = 20, size: int = 6, noise: float = 0.3, seed: int = 0):
    """A hand-made graph, nothing like the fixture: groups of accounts, each group on one device (the nodes after the
    accounts), each account paying the next one round its group, and with chance `noise` one account of another
    group. Returns x (is an account, is a device, log degree), the edge index both ways, and the account count."""
    rnd = random.Random(seed)
    accounts = n_groups * size
    edges = set()
    for g in range(n_groups):
        for k in range(size):
            a = g * size + k
            edges |= {(a, g * size + (k + 1) % size), (a, accounts + g)}
            if rnd.random() < noise:
                edges.add((a, rnd.choice([b for b in range(accounts) if b // size != g])))
    e = torch.tensor(sorted(edges)).t()
    edge_index = torch.cat([e, e.flip(0)], dim=1)
    n = accounts + n_groups
    is_account = (torch.arange(n) < accounts).float()
    degree = torch.bincount(edge_index[0], minlength=n).float()
    return torch.stack([is_account, 1 - is_account, degree.log1p()], dim=1), edge_index, accounts


# ---- the example -----------------------------------------------------------------------------------------------
def test_the_lpformer_example_is_importable_and_under_100_lines_of_code():
    import examples.lpformer as pkg

    assert run_model is pkg.run_model is example.run_model
    source = inspect.getsource(example)
    docstrings = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef) and ast.get_docstring(node, clean=False):
            first = node.body[0]
            docstrings.update(range(first.lineno, first.end_lineno + 1))
    code = [n for n, line in enumerate(source.splitlines(), 1)
            if line.strip() and not line.strip().startswith("#") and n not in docstrings]
    assert len(code) < 100, f"{len(code)} lines of code"


def test_run_model_writes_a_row_for_the_top_share_of_the_accounts_with_a_pair(trained):
    run, count, _ = trained
    df = model_file(run)
    assert df.schema == SCHEMA
    assert count == df.height > 0 and df["key"].n_unique() == df.height
    assert df["key"].to_list() == sorted(df["key"])
    assert set(df["key"]) <= set(SLICE)
    assert ((df["score"] > 0) & (df["score"] < 1)).all() and df["score"].null_count() == 0
    with_pair = candidates(run, SLICE).unique().numel()  # the accounts the model had a say on
    assert math.ceil(example.TOP_SHARE * with_pair) <= df.height < with_pair
    for e in map(json.loads, df["evidence"]):
        assert set(e) == {"candidates", "evidence_ids"}
        assert 1 <= len(e["evidence_ids"]) == min(e["candidates"], example.TOP_IDS)
        assert set(e["evidence_ids"]) <= set(SLICE)


def test_the_score_is_the_rank_of_the_strongest_pair_among_all_pairs(trained):
    """A mid-rank percentile of C pairs is (r - 0.5) / C with r a whole or half rank."""
    df = model_file(trained[0])
    c = candidates(trained[0], SLICE).size(1)
    for score in df["score"]:
        twice_rank = 2 * (score * c + 0.5)
        assert twice_rank == pytest.approx(round(twice_rank)) and 1 <= round(twice_rank) / 2 <= c


def test_the_same_seed_gives_the_same_scores(fixture_run, one_epoch):
    run_model(fixture_run, SLICE)
    first = model_file(fixture_run)
    run_model(fixture_run, SLICE)
    assert model_file(fixture_run).equals(first)  # exactly: CPU, one thread, one seed, the same graph


def test_another_seed_gives_other_scores(fixture_run, one_epoch, restore_settings):
    run_model(fixture_run, SLICE)
    first = model_file(fixture_run)
    restore_settings.setenv("LAB_SEED", "7")
    reload_settings()
    run_model(fixture_run, SLICE)
    other = model_file(fixture_run)
    assert (other["key"].to_list(), other["score"].to_list()) != (first["key"].to_list(), first["score"].to_list())


def test_with_keys_it_scores_only_those_accounts(fixture_run, one_epoch):
    keys = [*R1, *L1, *[f"A{i:04d}" for i in range(40, 70)]]
    count = run_model(fixture_run, keys)
    df = model_file(fixture_run)
    assert count == df.height > 0 and set(df["key"]) <= set(keys)
    assert all(set(json.loads(e)["evidence_ids"]) <= set(keys) for e in df["evidence"])


def test_an_empty_slice_writes_an_empty_file(fixture_run):
    assert run_model(fixture_run, []) == 0
    df = model_file(fixture_run)
    assert df.height == 0 and df.schema == SCHEMA


def test_over_the_cap_it_builds_nothing_and_says_why(fixture_run, one_epoch, restore_settings):
    models = fixture_run.paths.artifacts / "models"
    assert run_model(fixture_run, SLICE) > 0  # an earlier call's output, which must not outlive the cap
    restore_settings.setenv("LAB_LPFORMER_MAX_ACCOUNTS", "37")
    reload_settings()
    with restore_settings.context() as m:
        m.setattr(Run, "to_pyg", lambda *a, **k: pytest.fail("a graph was built over the cap"))
        assert run_model(fixture_run, SLICE) == 0
    assert not (models / "lpformer.parquet").exists()
    assert (models / "lpformer.skipped").read_text(encoding="utf-8") == (
        "The lpformer model did not run: 38 accounts is more than its cap of 37.\n")
    assert run_model(fixture_run) == 0  # no slice: every account in the store is counted
    assert (models / "lpformer.skipped").read_text(encoding="utf-8") == (
        "The lpformer model did not run: 200 accounts is more than its cap of 37.\n")
    restore_settings.setenv("LAB_LPFORMER_MAX_ACCOUNTS", "38")
    reload_settings()
    assert run_model(fixture_run, SLICE) > 0  # at the cap it runs, and the old reason is gone
    assert not (models / "lpformer.skipped").exists()


# ---- the pipeline's models step and the lpformer factor -----------------------------------------------------------
def test_over_the_cap_the_models_step_is_done_with_the_sentence_and_the_factor_skips_with_it(fixture_run,
                                                                                              restore_settings):
    from examples.tgn import example as tgn

    restore_settings.setenv("LAB_LPFORMER_MAX_ACCOUNTS", "37")
    reload_settings()
    restore_settings.setattr(tgn, "EPOCHS", 1)
    fixture_run.recipe = Recipe(models=["tgn", "lpformer"])
    write_slice(fixture_run)  # the step passes `current_slice(run)`: 38 accounts, one over the cap
    sentence = "The lpformer model did not run: 38 accounts is more than its cap of 37."
    with restore_settings.context() as m:
        m.setattr(example, "link_logits", lambda *a, **k: pytest.fail("LPFormer trained over the cap"))
        counts = _models(fixture_run)
    fixture_run.reload()
    step = fixture_run.manifest.step("models")
    assert counts["lpformer_accounts"] == 0 and counts["tgn_accounts"] > 0  # TGN ran first, as before
    assert step.status is StepStatus.DONE and step.counts == counts and step.note == sentence
    s = next(s for s in run_factors(fixture_run, SLICE).status if s.id == "lpformer")
    assert (s.status, s.reason, s.accounts) == ("skipped", sentence, 0)


def test_under_the_cap_the_models_step_counts_the_slice_and_the_factor_scores_it(fixture_run, one_epoch):
    fixture_run.recipe = Recipe(models=["lpformer"])
    write_slice(fixture_run)
    counts = _models(fixture_run)
    fixture_run.reload()
    step = fixture_run.manifest.step("models")
    scored = model_file(fixture_run)
    assert counts == {"lpformer_accounts": scored.height} and scored.height > 0 and set(scored["key"]) <= set(SLICE)
    assert step.status is StepStatus.DONE and step.counts == counts and step.note is None
    fr = run_factors(fixture_run, SLICE)
    s = next(s for s in fr.status if s.id == "lpformer")
    assert (s.status, s.accounts) == ("ran", scored.height)
    got = fr.results.filter(pl.col("factor_id") == "lpformer").sort("key")
    assert got["key"].to_list() == scored["key"].to_list() and got["score"].to_list() == scored["score"].to_list()


# ---- candidates and the model, on hand-made graphs ------------------------------------------------------------------
def test_candidates_are_two_hops_apart_never_paid_and_not_through_a_crowd():
    """Accounts 0 to 4. 0 and 1 share device 5 and both pay 2; 2, 3 and 4 share device 6; 3 pays 4."""
    e = torch.tensor([[0, 2], [1, 2], [3, 4], [0, 5], [1, 5], [2, 6], [3, 6], [4, 6]]).t()
    edge_index = torch.cat([e, e.flip(0)], dim=1)
    # at most two neighbours: 2 and device 6 have three, so only device 5 joins anyone
    assert example.two_hop_pairs(edge_index, 7, 5, 2).tolist() == [[0], [1]]
    # at most three: device 6 joins 2, 3 and 4, but 3 and 4 have paid each other
    assert example.two_hop_pairs(edge_index, 7, 5, 3).tolist() == [[0, 2, 2], [1, 3, 4]]
    assert example.two_hop_pairs(edge_index[:, :0], 0, 0, 50).shape == (2, 0)


def test_an_edge_given_twice_changes_nothing(one_thread, one_epoch):
    """Each sparse matrix the model reads has every entry once, so a repeated edge neither raises nor moves a score."""
    x, edge_index, accounts = groups(n_groups=4)
    pairs = example.two_hop_pairs(edge_index, x.size(0), accounts, 50)
    twice = torch.cat([edge_index, edge_index.flip(1)], dim=1)
    adj = example.adjacency(twice, x.size(0))
    assert adj.is_coalesced() and adj.values().eq(1).all() and adj._nnz() == edge_index.size(1)
    once = example.link_logits(x, edge_index, accounts, pairs, seed=42)
    again = example.link_logits(x, twice, accounts, pairs, seed=42)
    assert once.shape == (pairs.size(1),) and bool(torch.isfinite(once).all()) and once.equal(again)


def test_the_model_learns_groups(one_thread):
    """Twenty groups of six accounts, each group on one device, paying round the group, and about one account in
    three also paying an account of another group. A candidate is either two accounts of one group that never paid
    each other (180 pairs) or two accounts of different groups joined through a payment (169). The share of
    (same group, other group) candidate pairs in which the same-group pair scores higher was, at the default five
    epochs on one thread, 0.817, 0.875 and 0.853 for seeds 42, 1 and 2, in 1.6 seconds each after the first call
    (the first compiles PageRank: 20.7 to 22.8 seconds in three processes). Untrained (no epoch) it was 0.513, 0.107
    and 0.720; thirty epochs gave 0.853, 0.835 and 0.863. Measured on one Windows laptop, CPU, torch 2.12.1 and
    PyG 2.8.1. On Linux, in CI's uv image on four cores of the same laptop, five epochs gave 0.814, 0.881 and 0.855,
    the same in two processes: the platforms repeat themselves but not each other."""
    x, edge_index, accounts = groups()
    pairs = example.two_hop_pairs(edge_index, x.size(0), accounts, 50)
    rank = example.link_logits(x, edge_index, accounts, pairs, seed=42).argsort().argsort().double()
    same = pairs[0] // 6 == pairs[1] // 6
    inside, across = rank[same], rank[~same]
    assert (inside.numel(), across.numel()) == (180, 169)
    above = (inside.sum() - inside.numel() * (inside.numel() - 1) / 2) / (inside.numel() * across.numel())
    assert float(above) > 0.75


# ---- PageRank and the numba lock -------------------------------------------------------------------------------
def test_pagerank_runs_under_the_numba_lock_and_training_does_not(one_thread, one_epoch, monkeypatch):
    held = {"pagerank": [], "forward": []}
    pagerank, forward = LPFormer.calc_sparse_ppr, LPFormer.forward

    def watched_pagerank(self, *a, **k):
        held["pagerank"].append(NUMBA_LOCK.locked())
        return pagerank(self, *a, **k)

    def watched_forward(self, *a, **k):
        held["forward"].append(NUMBA_LOCK.locked())
        return forward(self, *a, **k)

    monkeypatch.setattr(LPFormer, "calc_sparse_ppr", watched_pagerank)
    monkeypatch.setattr(LPFormer, "forward", watched_forward)
    x, edge_index, accounts = groups(n_groups=4)
    example.link_logits(x, edge_index, accounts, example.two_hop_pairs(edge_index, x.size(0), accounts, 50), seed=42)
    assert held["pagerank"] == [True] and held["forward"] and not any(held["forward"])
    assert not NUMBA_LOCK.locked()


def test_two_threads_reach_pagerank_one_at_a_time_and_both_finish(monkeypatch):
    """Each thread waits a moment inside PageRank, long enough for the other to arrive were nothing holding it back."""
    pagerank, inside, most, count = LPFormer.calc_sparse_ppr, [0], [0], threading.Lock()

    def slow_pagerank(self, *a, **k):
        with count:
            inside[0] += 1
            most[0] = max(most[0], inside[0])
        time.sleep(0.2)
        try:
            return pagerank(self, *a, **k)
        finally:
            with count:
                inside[0] -= 1

    monkeypatch.setattr(LPFormer, "calc_sparse_ppr", slow_pagerank)
    monkeypatch.setattr(example, "EPOCHS", 0)  # PageRank is all it does: no epoch, and no pair to score
    x, edge_index, accounts = groups(n_groups=4)
    start, done, errors = threading.Barrier(2), [], []

    def work():
        try:
            start.wait()
            done.append(example.link_logits(x, edge_index, accounts, torch.empty(2, 0, dtype=torch.long), seed=42))
        except Exception as e:  # noqa: BLE001 the assertion below names it
            errors.append(repr(e))

    threads = [threading.Thread(target=work) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert errors == [] and len(done) == 2 and most[0] == 1


# ---- the ending: stage, then push ----------------------------------------------------------------------------------
def test_the_main_block_stages_risk_lpformer_and_previews_the_push(fixture_run, monkeypatch, capsys):
    """`python -m examples.lpformer.example`: the slice from `current_slice`, the model, `run.stage`, `run.push()`."""
    run = fixture_run
    write_slice(run)
    monkeypatch.setattr(lab, "run", lambda *a, **k: run)
    monkeypatch.setattr(Run, "push", lambda self, confirm=False: f"PREVIEW confirm={confirm}")  # the real one needs Aura
    runpy.run_path(example.__file__, run_name="__main__")
    assert capsys.readouterr().out.strip().endswith("PREVIEW confirm=False")
    scored = model_file(run)
    assert 0 < scored.height and set(scored["key"]) <= set(SLICE)
    query = "MATCH (a:Account) RETURN a.account_id AS k, a.risk_lpformer AS v"
    staged = {r["k"]: r["v"] for r in rows(run.push_store(), query)}
    assert staged == pytest.approx(dict(zip(scored["key"], scored["score"], strict=True)))


def test_the_main_block_over_the_cap_says_why_and_stages_nothing(fixture_run, monkeypatch, restore_settings):
    run = fixture_run
    write_slice(run)
    restore_settings.setenv("LAB_LPFORMER_MAX_ACCOUNTS", "10")
    reload_settings()
    monkeypatch.setattr(lab, "run", lambda *a, **k: run)
    monkeypatch.setattr(Run, "stage", lambda *a, **k: pytest.fail("nothing is staged over the cap"))
    with pytest.raises(SystemExit, match="did not run: 38 accounts is more than its cap of 10"):
        runpy.run_path(example.__file__, run_name="__main__")
