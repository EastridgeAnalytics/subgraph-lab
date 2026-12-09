"""The PyTorch Geometric adapter: the slice as a `Data` object (page 03)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import numpy as np
import polars as pl

from lab.packs.fraud.adapters import reads

if TYPE_CHECKING:
    from torch_geometric.data import Data

    from lab.packs.fraud.run import Run


@dataclass
class PygGraph:
    """`data` plus the maps back to the store. Index `i` of `data` is `node_keys[i]`."""

    data: Data
    node_keys: list[str]  # "Label:key" per node index
    node_labels: list[str]  # the label per node index
    account_index: dict[str, int]  # account key -> node index


def to_pyg(run: Run, keys: list[str] | None = None, nodes: Literal["all", "accounts"] = "all",
           features: bool = False) -> PygGraph:
    """The slice as an undirected PyG graph, with no features by default: Node2Vec and GraphSAGE take the structure.

    `keys` are the slice's account keys; None is the whole run store. Accounts come first, sorted by key, so an
    account's index is the same here and in `to_temporal`. Then, with `nodes="all"`, the identifier nodes the
    slice's accounts link to (device, email, address and the rest of the recipe's mapping), sorted by label and
    key, with an edge from each account to each of its identifiers. Payments between accounts in scope are edges
    in both modes, one per pair however many payments there are. An identifier no account in scope links to is
    not a node. `edge_index` is long, [2, E], with both directions of every edge.

    With `features=True`, for LPFormer, `data.x` is float32, one row per node: a one-hot of the node's label (the
    mapping's account label, then its identifier labels in order), the log of one plus its degree, and for an
    account the log of one plus each of four numbers: its payments out and in (counts, between accounts in scope)
    and their amounts out and in. An identifier's four payment columns are zero; a missing or negative amount counts
    as zero.
    """
    if nodes not in ("all", "accounts"):
        raise ValueError(f"nodes must be 'all' or 'accounts', not {nodes!r}")
    import torch
    from torch_geometric.data import Data
    from torch_geometric.utils import to_undirected

    g = run.recipe.graph
    acc = _indexed(reads.accounts(run, keys))
    n_acc = acc.height
    node_keys = [f"{g.account_label}:{k}" for k in acc["key"]]
    node_labels = [g.account_label] * n_acc

    pairs = reads.payments(run, keys, detail=False)
    edges = [
        pairs.join(acc.rename({"key": "src", "idx": "s"}), on="src")
        .join(acc.rename({"key": "dst", "idx": "d"}), on="dst")
        .select(pl.col("s").alias("src"), pl.col("d").alias("dst"))
    ]

    if nodes == "all":
        links = reads.identifiers(run, keys)
        ident = _indexed(links.select("label", "identifier").unique().sort("label", "identifier"), offset=n_acc)
        node_keys += [f"{lab}:{k}" for lab, k in zip(ident["label"], ident["identifier"], strict=True)]
        node_labels += ident["label"].to_list()
        edges.append(
            links.join(acc.rename({"key": "account", "idx": "src"}), on="account")
            .join(ident.rename({"idx": "dst"}), on=["label", "identifier"])
            .select("src", "dst")
        )

    both = pl.concat(edges)
    num_nodes = len(node_keys)
    edge_index = torch.from_numpy(np.stack([both["src"].to_numpy(), both["dst"].to_numpy()]))
    edge_index = to_undirected(edge_index, num_nodes=num_nodes)  # both directions, duplicates merged
    data = Data(edge_index=edge_index, num_nodes=num_nodes)
    if features:
        data.x = _features(run, keys, acc, node_labels, edge_index)
    return PygGraph(
        data=data,
        node_keys=node_keys,
        node_labels=node_labels,
        account_index=dict(zip(acc["key"], acc["idx"], strict=True)),
    )


def _features(run: Run, keys: list[str] | None, acc: pl.DataFrame, labels: list[str], edge_index):
    """`data.x` for `to_pyg(features=True)`, as its docstring says. `acc` is the accounts with their node index."""
    import torch

    g = run.recipe.graph
    names = list(dict.fromkeys([g.account_label, *(link.label for link in g.identifiers)]))
    onehot = np.array([[label == name for name in names] for label in labels], dtype=np.float32)
    degree = np.bincount(edge_index[0].numpy(), minlength=len(labels)).astype(np.float32)
    pay = reads.payments(run, keys).select("src", "dst", amount=pl.col("amount").fill_null(0.0).clip(lower_bound=0.0))
    flow = acc
    for side, way in (("src", "out"), ("dst", "in")):
        sums = pay.group_by(side).agg(pl.len().alias(f"n_{way}"), pl.col("amount").sum().alias(f"amount_{way}"))
        flow = flow.join(sums.rename({side: "key"}), on="key", how="left")
    flow = flow.sort("idx").fill_null(0)
    money = np.zeros((len(labels), 4), dtype=np.float32)
    payments = pl.col("n_out", "n_in", "amount_out", "amount_in")
    money[: acc.height] = flow.select(payments.cast(pl.Float64).log1p()).to_numpy()
    x = np.concatenate([onehot.reshape(len(labels), len(names)), np.log1p(degree)[:, None], money], axis=1)
    return torch.from_numpy(x.astype(np.float32))


def _indexed(df: pl.DataFrame, offset: int = 0) -> pl.DataFrame:
    """The frame with an Int64 column `idx` counting rows from `offset`."""
    return df.with_row_index("idx", offset=offset).with_columns(pl.col("idx").cast(pl.Int64))
