"""Node2Vec: PyG's own example (examples/node2vec.py in PyTorch Geometric), adapted to the lab (page 03).

What changed from PyG's version: the graph is the slice instead of Cora, the width and seed come from the caller,
it is seeded and CPU only, it returns the embeddings instead of plotting them, and the ending hands them to
`run.stage(df)` and `run.push()`. The walks are shorter and fewer, the steps smaller and the learning rate higher,
so a few epochs on a small graph are enough (on the fixture, five epochs take about three seconds and put a
planted ring's members among each other's ten nearest accounts). The training loop, `embed`, is the lab's core
(`lab/mapping/embed.py`, page 10), so it exists there and nowhere else; this example runs it on the slice, and the
first pass (`lab/packs/fraud/slice/first_pass.py`) calls it through here.

    uv run python -m examples.node2vec.example
"""
from __future__ import annotations

from lab.mapping.embed import EPOCHS, embed

__all__ = ["EPOCHS", "embed"]


if __name__ == "__main__":
    import polars as pl

    import lab
    from lab.settings import get_settings

    run = lab.run()
    graph = run.to_pyg(nodes="all")
    z = embed(graph, get_settings().embedding_dim, get_settings().seed)
    keys = list(graph.account_index)  # account keys; their rows come first in `z`
    rows = z[[graph.account_index[k] for k in keys]].tolist()
    run.stage(pl.DataFrame({run.recipe.graph.account_key: keys, "risk_embedding": rows}))
    print(run.push())
