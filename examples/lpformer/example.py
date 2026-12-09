"""LPFormer: PyG's own example (examples/lpformer.py in PyTorch Geometric), adapted to score accounts (page 03).

What changed from PyG's version: the graph is the run's slice from `to_pyg(features=True)`, accounts and the
identifiers they use with each node's label, degree and payments as features, instead of an OGB dataset, with no
train, validation and test split and no Hits@K (the lab makes no accuracy claim on the score). The links it learns
are the payment pairs; an account's links to its identifiers stay in the graph and are never masked, and the
negatives are random pairs of accounts, not of any nodes. PageRank runs at eps 1e-3, not 5e-5: a coarser matrix with
far fewer entries. There is one transformer layer, and the GCN cache is off because the masked adjacency changes
every batch. Every sparse matrix the model reads is coalesced with no entry twice, because PyG's GCN marks the matrix
it is given as coalesced without coalescing it, and the model then trusts the mark. PageRank runs under the lab's
`NUMBA_LOCK`, as the map's UMAP does, so at most one thread at a time runs either. It is seeded, CPU only and
single-threaded, so the same seed repeats a run on one machine. After the last epoch it scores each pair of accounts
two hops apart that never paid each other. An account's score is the rank of its strongest pair among all the pairs,
and only the top `TOP_SHARE` of the accounts with a pair get a row. The ending hands the scores to `run.stage(df)`
and `run.push()`.

    uv run python -m examples.lpformer.example
"""
import math

import polars as pl
import torch
from torch.utils.data import DataLoader
from torch_geometric.nn.models import LPFormer

from lab.common import NUMBA_LOCK, canonical_json, get_logger
from lab.packs.fraud.model_cap import over_cap
from lab.settings import get_settings

log = get_logger("examples.lpformer")

HIDDEN = 64  # PyG: 64
GNN_LAYERS = 2  # PyG: 3
EPOCHS = 5  # PyG: 100
BATCH_SIZE = 1024  # PyG: 32768; also the scoring batch
LEARNING_RATE = 0.001  # PyG: 0.001
DROPOUT = 0.1  # PyG: 0.1, in the GNN and the transformer
EPS = 1e-3  # PyG: 5e-5, the PageRank precision
TOP_SHARE = 0.10  # not in PyG: the share of the accounts with a pair that get a row
TOP_IDS = 5  # not in PyG: the predicted counterparties an account's evidence names


def adjacency(edge_index: torch.Tensor, n: int) -> torch.Tensor:
    """The n x n matrix of ones at `edge_index`, each entry once and coalesced: the model reads anything else wrong."""
    index = edge_index.unique(dim=1)
    return torch.sparse_coo_tensor(index, torch.ones(index.size(1)), (n, n), check_invariants=True).coalesce()


def two_hop_pairs(edge_index: torch.Tensor, num_nodes: int, accounts: int, shared_max: int) -> torch.Tensor:
    """[2, C]: the pairs of accounts (i < j) with a common neighbour that has at most `shared_max` neighbours, and no
    payment between them. Accounts are nodes 0 to `accounts - 1`, as `to_pyg` numbers them."""
    degree = torch.bincount(edge_index[0], minlength=num_nodes)
    hop = edge_index[:, (edge_index[0] < accounts) & (degree[edge_index[1]] <= shared_max)]
    a = torch.sparse_coo_tensor(hop, torch.ones(hop.size(1)), (accounts, num_nodes), check_invariants=True).coalesce()
    i, j = torch.sparse.mm(a, a.t().coalesce()).coalesce().indices()  # one sparse product: the common neighbours
    paid = edge_index[:, (edge_index < accounts).all(0)]
    keep = (i < j) & ~torch.isin(i * accounts + j, paid[0] * accounts + paid[1])
    return torch.stack([i[keep], j[keep]])


def link_logits(x: torch.Tensor, edge_index: torch.Tensor, accounts: int, pairs: torch.Tensor, seed: int):
    """Train LPFormer on the payment pairs against random pairs of accounts, then return one logit per column of
    `pairs`. Accounts are nodes 0 to `accounts - 1`; `edge_index` holds both directions of every edge."""
    torch.manual_seed(seed)
    adj = adjacency(edge_index, x.size(0))
    edge_index = adj.indices().contiguous()  # each edge once: a twin of a batch's link would leak it to the model
    paid = (edge_index < accounts).all(0)
    pos = edge_index[:, paid & (edge_index[0] < edge_index[1])]  # each payment pair once
    links = edge_index[:, ~paid]  # accounts to identifiers, both ways: never masked
    model = LPFormer(x.size(-1), HIDDEN, num_gnn_layers=GNN_LAYERS, gnn_dropout=DROPOUT,
                     transformer_dropout=DROPOUT, num_transformer_layers=1, gcn_cache=False)
    with NUMBA_LOCK:  # PageRank is numba's parallel code: one thread at a time, for this call only
        ppr = model.calc_sparse_ppr(edge_index, x.size(0), eps=EPS).coalesce()
    optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
    for epoch in range(1, EPOCHS + 1):
        model.train()
        total_loss = 0.0
        for perm in DataLoader(range(pos.size(1)), BATCH_SIZE, shuffle=True):
            edges = pos[:, perm]
            rest = pos[:, ~torch.isin(torch.arange(pos.size(1)), perm)]  # PyG: the batch's own links are hidden
            masked = adjacency(torch.cat([links, rest, rest.flip(0)], dim=1), x.size(0))
            pos_out = model(edges, x, masked, ppr)
            neg_out = model(torch.randint(0, accounts, edges.shape), x, adj, ppr)  # negatives among accounts only
            # PyG's pos_loss + neg_loss
            loss = -torch.log(torch.sigmoid(pos_out) + 1e-6).mean() - torch.log(1 - torch.sigmoid(neg_out) + 1e-6).mean()
            loss.backward()
            optimizer.step()
            optimizer.zero_grad()
            total_loss += loss.item() * edges.size(1)
        log.info("lpformer epoch %d: loss %.4f", epoch, total_loss / max(pos.size(1), 1))
    model.eval()
    with torch.no_grad():  # PyG's test(), on the candidate pairs
        out = [model(pairs[:, i:i + BATCH_SIZE], x, adj, ppr) for i in range(0, pairs.size(1), BATCH_SIZE)]
    return torch.cat(out) if out else torch.empty(0)


def run_model(run, keys: list[str] | None = None) -> int:
    """Write `artifacts/models/lpformer.parquet` (key, score, evidence) for the slice `keys`; return its rows.

    The score is the mid-rank percentile, among all the candidate pairs, of the account's strongest pair: in (0, 1).
    Only the top `TOP_SHARE` of the accounts with a pair get a row, ties kept; an account with none has no row, and
    with no payment between accounts in scope there is nothing to learn and no row. Over `LAB_LPFORMER_MAX_ACCOUNTS`
    accounts nothing is built: the file is removed, `lpformer.skipped` says why, and the count is 0.
    """
    s = get_settings()
    if over_cap(run, keys, "lpformer", s.lpformer_max_accounts):
        return 0
    g = run.to_pyg(keys=keys, nodes="all", features=True)
    names, ei = list(g.account_index), g.data.edge_index
    pairs = two_hop_pairs(ei, g.data.num_nodes, len(names), s.shared_max)
    # with no payment between accounts in scope there is nothing to learn, so no pair is scored
    pairs = pairs if bool((ei < len(names)).all(0).any()) else pairs[:, :0]
    threads = torch.get_num_threads()
    torch.set_num_threads(1)  # floats added in parallel have no fixed order, so a seed alone would not repeat
    try:
        logit = link_logits(g.data.x, ei, len(names), pairs, s.seed) if pairs.size(1) else torch.empty(0)
    finally:
        torch.set_num_threads(threads)
    c = pl.DataFrame({"i": pairs[0].numpy(), "j": pairs[1].numpy(), "logit": logit.numpy()})
    c = c.with_columns(pct=(pl.col("logit").rank("average") - 0.5) / c.height)  # as TGN ranks
    both = pl.concat([c, c.select(i="j", j="i", logit="logit", pct="pct")])  # a pair counts for both its accounts
    best = both.sort("logit", "j", descending=[True, False]).group_by("i", maintain_order=True).agg(
        score=pl.col("pct").first(), n=pl.len(), ids=pl.col("j").head(TOP_IDS))
    top = best.filter(pl.col("score").rank("min", descending=True) <= math.ceil(TOP_SHARE * best.height))
    scores = pl.DataFrame({
        "key": [names[i] for i in top["i"]], "score": top["score"],
        "evidence": [canonical_json({"candidates": n, "evidence_ids": [names[j] for j in ids]})
                     for n, ids in zip(top["n"], top["ids"], strict=True)],
    }, schema={"key": pl.Utf8, "score": pl.Float64, "evidence": pl.Utf8}).sort("key")
    path = run.paths.artifacts / "models" / "lpformer.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    scores.write_parquet(path)
    return scores.height


if __name__ == "__main__":
    import lab
    from lab.packs.fraud.slice.search import current_slice

    run = lab.run()
    path = run.paths.artifacts / "models" / "lpformer.parquet"
    if not run_model(run, current_slice(run)) and not path.exists():
        raise SystemExit(path.with_suffix(".skipped").read_text(encoding="utf-8"))
    df = pl.read_parquet(path)
    run.stage(df.select(pl.col("key").alias(run.recipe.graph.account_key), pl.col("score").alias("risk_lpformer")))
    print(run.push())
