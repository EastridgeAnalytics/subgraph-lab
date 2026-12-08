"""Training (page 09, "Learning", step 3).

Train on the training decision points only, from a `HeteroData` of the training conversations only, LAB_NEXT_ACTION_EPOCHS
epochs, Adam at LAB_NEXT_ACTION_LEARNING_RATE, seeded with LAB_NEXT_ACTION_SEED, CPU, one thread, no workers. Two losses on the same
network (`gnn.NextActionGNN`):

- the value head: the squared error between the estimated return of the logged action and its return
  (`dataset.decision_points`), each point weighted by 1 / propensity clipped at 10, so the actions the logged agent
  rarely took (its exploration) count for what they are;
- the behaviour head: cross-entropy of the logged action among the allowed ones, the model's own estimate of what the
  logged agent does. The policy uses it to price a departure from the logs (`gnn.NextActionGNN.score`,
  LAB_NEXT_ACTION_DEPARTURE_PRICE).

Each graph step (forward and backward through the GNN) is followed by LAB_NEXT_ACTION_HEAD_STEPS passes of the head alone over the
same node vectors, in mini-batches: the graph pass is the expensive part, and the head needs the steps.

No conversation is ever scored with itself in the graph. Each epoch splits the training conversations into batches;
a batch's decision points are scored with the graph minus that batch's conversations and their turns (their edges are
dropped for that step), so a decision point never sees its own later turns through its customer or its asset. At
inference the whole training graph is there and the held-out conversation is not in it: the same situation.

    python -m lab.packs.next_action.model.train --frames DIR [--epochs N] [--evaluate]

makes a run from a generator folder, fills its store, trains, and with `--evaluate` evaluates and prints the table.

The model track owns this file.
"""
from __future__ import annotations

import argparse
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from lab.packs.next_action.contracts.graph import ACTION, ACTION_IDS, CONVERSATION, TURN
from lab.packs.next_action.model import checkpoint
from lab.packs.next_action.model.dataset import GAMMA, Batch, Vocab, decision_points, encode

if TYPE_CHECKING:
    import torch

    from lab.packs.next_action.graphdata.frames import GraphFrames
    from lab.packs.next_action.run import NextActionRun

CONVERSATIONS_PER_BATCH = 112  # five batches per epoch at the default size
PROPENSITY_CLIP = 10.0
WEIGHT_DECAY = 0.0
BEHAVIOUR_WEIGHT = 1.0  # the behaviour head: which allowed action the logged agent took (cross-entropy)
HEAD_BATCH = 128
# LAB_NEXT_ACTION_DROPOUT, LAB_NEXT_ACTION_HEAD_STEPS and LAB_NEXT_ACTION_DEPARTURE_PRICE (the price of departing from the logged agent, per nat,
# `gnn.NextActionGNN.score`) are judgment numbers in `lab.settings`, on page 07.
MLP_FOLDER = "mlp"  # artifacts/mlp/: the same value model without message passing, the baseline beside the GNN
TARGET = ("quality / 100 of the conversation the decision was in (the observable return), credited to every decision; "
          "squared error weighted by min(1 / propensity, 10); plus cross-entropy of the logged action (behaviour)")


@dataclass
class TrainResult:
    model_hash: str
    epochs: int
    seconds: float
    loss: list[float] = field(default_factory=list)
    decision_points: int = 0
    seconds_per_epoch: float = 0.0
    mlp_hash: str | None = None
    mlp_seconds: float = 0.0


@contextmanager
def one_thread():
    """Floats added in parallel have no fixed order, so a seed alone would not repeat a run (as in examples/tgn)."""
    import torch

    before = torch.get_num_threads()
    torch.set_num_threads(1)
    try:
        yield
    finally:
        torch.set_num_threads(before)


@dataclass
class TrainingGraph:
    data: Any  # HeteroData, undirected
    keys: dict[str, list[str]]
    owners: dict[tuple, Any]  # edge type -> the conversation index each edge belongs to, -1 for shared edges
    conversations: list[str]


def training_graph(graph: GraphFrames) -> TrainingGraph:
    """The training conversations only, with every shared node, made undirected; and which conversation owns each edge."""
    import torch
    from torch_geometric.transforms import ToUndirected

    from lab.packs.next_action.graphdata.hetero import to_hetero

    conv = graph.nodes[CONVERSATION]
    train_ids = sorted(conv.filter(conv["split"] == "train")["conversation_id"].to_list())
    h = to_hetero(graph, train_ids)
    data = ToUndirected()(h.data)
    n_turns = data[TURN].num_nodes
    turn_conv = torch.full((n_turns,), -1, dtype=torch.long)
    has_turn = data[CONVERSATION, "HAS_TURN", TURN].edge_index
    turn_conv[has_turn[1]] = has_turn[0]
    owners = {}
    for et in data.edge_types:
        s, _, d = et
        ei = data[et].edge_index
        if s == CONVERSATION:
            owners[et] = ei[0].clone()
        elif d == CONVERSATION:
            owners[et] = ei[1].clone()
        elif s == TURN:
            owners[et] = turn_conv[ei[0]]
        elif d == TURN:
            owners[et] = turn_conv[ei[1]]
        else:
            owners[et] = torch.full((ei.shape[1],), -1, dtype=torch.long)
    return TrainingGraph(data=data, keys=h.keys, owners=owners, conversations=train_ids)


def build_model(tg: TrainingGraph, hidden: int, layers: int, dropout: float | None = None):
    from lab.packs.next_action.model.gnn import NextActionGNN
    from lab.settings import get_settings

    dropout = get_settings().next_action_dropout if dropout is None else dropout
    data = tg.data
    node_types, edge_types = data.metadata()
    index = {k: i for i, k in enumerate(tg.keys[ACTION])}
    config = {
        "node_types": list(node_types), "edge_types": [list(e) for e in edge_types], "hidden": hidden,
        "layers": layers, "n_actions": len(ACTION_IDS),
        "num_nodes": {t: int(data[t].num_nodes) for t in node_types},
        "in_dims": {t: int(data[t].x.shape[1]) for t in node_types},
        "action_order": [index[a] for a in ACTION_IDS], "dropout": dropout,
    }
    model = NextActionGNN((config["node_types"], edge_types), hidden, layers, config["n_actions"],
                   num_nodes=config["num_nodes"], in_dims=config["in_dims"], action_order=config["action_order"],
                   dropout=dropout)
    return model, config


def _losses(model, h, sub: Batch, action, target, w):
    """(weighted squared error, the full loss, the weight) for one batch of decision points."""
    import torch

    out = model.outputs(h, sub)
    taken = out[..., 0].gather(1, action.unsqueeze(1)).squeeze(1)
    mse = (w * (torch.sigmoid(taken) - target) ** 2).sum() / w.sum()
    behave = out[..., 1].masked_fill(~sub.allowed, float("-inf"))
    loss = mse + BEHAVIOUR_WEIGHT * torch.nn.functional.cross_entropy(behave, action)
    return mse, loss, w.sum()


def fit(model, tg: TrainingGraph, batch: Batch, point_conv: torch.Tensor, action: torch.Tensor, target: torch.Tensor,
        weight: torch.Tensor, *, epochs: int, lr: float, seed: int, head_steps: int | None = None
        ) -> tuple[list[float], list[float]]:
    """Train in place. Returns the weighted squared error per epoch and the seconds per epoch."""
    import torch

    from lab.settings import get_settings

    head_steps = get_settings().next_action_head_steps if head_steps is None else head_steps
    data = tg.data
    x = {t: data[t].x for t in data.node_types}
    edges = {et: data[et].edge_index for et in data.edge_types}
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=WEIGHT_DECAY)
    gen = torch.Generator().manual_seed(seed)
    n_conv = len(tg.conversations)
    losses, seconds = [], []
    model.train()
    for _ in range(epochs):
        t0 = time.perf_counter()
        order = torch.randperm(n_conv, generator=gen)
        total, wsum = 0.0, 0.0
        for chunk in order.split(CONVERSATIONS_PER_BATCH):
            pts = torch.isin(point_conv, chunk).nonzero().squeeze(1)
            if pts.numel() == 0:
                continue
            masked = ({et: ei[:, ~torch.isin(tg.owners[et], chunk)] for et, ei in edges.items()}
                      if model.layers else edges)
            h = model.encode_nodes(x, masked)
            mse, loss, wsub = _losses(model, h, batch.take(pts), action[pts], target[pts], weight[pts])
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += mse.item() * float(wsub)
            wsum += float(wsub)
            # then a few cheap steps of the head alone on the same node vectors, in mini-batches
            hd = {t: v.detach() for t, v in h.items()}
            for _ in range(head_steps):
                for mb in pts[torch.randperm(len(pts), generator=gen)].split(HEAD_BATCH):
                    _, loss, _ = _losses(model, hd, batch.take(mb), action[mb], target[mb], weight[mb])
                    opt.zero_grad()
                    loss.backward()
                    opt.step()
        losses.append(round(total / max(wsum, 1e-12), 6))
        seconds.append(time.perf_counter() - t0)
    model.eval()
    model.freeze_context(x, edges)
    return losses, seconds


def train(run: NextActionRun, *, epochs: int | None = None, mlp: bool = True) -> TrainResult:
    """Read the graph from the run's Relate store, build the training graph from `split = train` conversations only,
    train, save the checkpoint (`checkpoint.save`) into `run.paths.artifacts`, and record the `dataset` and `train`
    steps and `manifest.model_hash`. With `mlp`, also train the no-graph baseline into `artifacts/mlp/`."""
    import torch

    from lab.common.ids import iso_utc
    from lab.packs.next_action.graphdata.frames import read_graph
    from lab.settings import get_settings

    s = get_settings()
    epochs = s.next_action_epochs if epochs is None else epochs
    run.manifest.start("dataset")
    run.save()
    conn = run.store(read_only=True)
    try:
        graph = read_graph(conn)
    finally:
        conn.close()
    tg = training_graph(graph)
    points = decision_points(graph, "train")
    train_set = set(tg.conversations)
    stray = set(points.frame["conversation_id"]) - train_set
    if stray:
        raise RuntimeError(f"decision points from conversations outside training: {sorted(stray)[:5]}")
    vocab = Vocab.build(graph, tg.keys)
    batch = encode(points.views, vocab)
    conv_index = {c: i for i, c in enumerate(tg.conversations)}
    point_conv = torch.tensor([conv_index[c] for c in points.frame["conversation_id"]], dtype=torch.long)
    action = torch.tensor([ACTION_IDS.index(a) for a in points.frame["action_id"]], dtype=torch.long)
    target = torch.tensor(points.frame["reward"].to_list(), dtype=torch.float32)
    weight = torch.tensor(points.frame["propensity"].to_list(), dtype=torch.float32).clamp(min=1e-6).reciprocal()
    weight = weight.clamp(max=PROPENSITY_CLIP)
    nodes = sum(int(tg.data[t].num_nodes) for t in tg.data.node_types)
    edges = sum(int(tg.data[e].edge_index.shape[1]) for e in tg.data.edge_types)
    run.manifest.finish("dataset", {"decision_points": len(points.views), "conversations": len(tg.conversations),
                                    "nodes": nodes, "edges": edges},
                        note="training conversations only; the training graph holds no test or holdout conversation")
    run.manifest.relate["dataset"] = "the graph read from the run's Relate store through Arrow"
    run.manifest.start("train")
    run.save()

    def one(layers: int, folder: Path, kind: str) -> tuple[str, list[float], list[float]]:
        with one_thread():
            torch.manual_seed(s.next_action_seed)
            model, config = build_model(tg, s.next_action_hidden, layers)
            losses, secs = fit(model, tg, batch, point_conv, action, target, weight, epochs=epochs,
                               lr=s.next_action_learning_rate, seed=s.next_action_seed)
        meta = {"kind": kind, "config": config, "vocab": vocab.to_dict(), "run_id": run.id, "seed": s.next_action_seed,
                "epochs": epochs, "learning_rate": s.next_action_learning_rate, "gamma": GAMMA, "target": TARGET,
                "loss": losses, "seconds": round(sum(secs), 3),
                "seconds_per_epoch": round(sum(secs) / max(len(secs), 1), 4),
                "decision_points": len(points.views), "train_conversations": len(tg.conversations),
                "conversations_per_batch": CONVERSATIONS_PER_BATCH, "propensity_clip": PROPENSITY_CLIP,
                "dropout": s.next_action_dropout, "head_steps": s.next_action_head_steps, "head_batch": HEAD_BATCH,
                "behaviour_weight": BEHAVIOUR_WEIGHT, "temperature": s.next_action_departure_price,
                "weight_decay": WEIGHT_DECAY,
                "trained_at": iso_utc()}
        return checkpoint.save(model, folder, meta), losses, secs

    model_hash, losses, secs = one(s.next_action_layers, run.paths.artifacts, "gnn")
    result = TrainResult(model_hash=model_hash, epochs=epochs, seconds=round(sum(secs), 3), loss=losses,
                         decision_points=len(points.views), seconds_per_epoch=round(sum(secs) / max(epochs, 1), 4))
    if mlp:
        mlp_hash, _, mlp_secs = one(0, run.paths.artifacts / MLP_FOLDER, "mlp")
        result.mlp_hash, result.mlp_seconds = mlp_hash, round(sum(mlp_secs), 3)
    run.manifest.model_hash = model_hash
    run.manifest.finish("train", {"epochs": epochs, "decision_points": len(points.views),
                                  "milliseconds": int(result.seconds * 1000),
                                  "mlp_milliseconds": int(result.mlp_seconds * 1000)},
                        note="loss per epoch: " + " ".join(f"{v:.4f}" for v in losses))
    run.manifest.relate["train"] = "none: trains in memory on the graph read from the run store"
    run.save()
    return result


# ---- the command ---------------------------------------------------------------------------------------------------
def fill_store(run: NextActionRun) -> str:
    """The run store for a run from frames: the data track's `pull` when it is built, else `build_store` directly."""
    from lab.packs.next_action.graphdata.pull import pull
    from lab.packs.next_action.graphdata.store import build_store

    try:
        pull(run)
        return "pull"
    except NotImplementedError:
        run.reload()
        run.manifest.start("pull")
        counts = build_store(Path(run.spec.frames_dir), run.paths.store)
        run.manifest.finish("pull", counts, note="frames: built with graphdata.store.build_store (pull not built here)")
        run.manifest.relate["pull"] = "frames: the run store built from a generator folder, not through relate pull"
        run.save()
        return "frames"


def main(argv: list[str] | None = None) -> int:
    import os

    os.environ.setdefault("DO_NOT_TRACK", "1")
    p = argparse.ArgumentParser(prog="python -m lab.packs.next_action.model.train",
                                description="train the next-best-action model on a generator folder")
    p.add_argument("--frames", required=True, help="the generator folder (python -m lab.packs.next_action generate)")
    p.add_argument("--epochs", type=int, default=None, help="default LAB_NEXT_ACTION_EPOCHS")
    p.add_argument("--no-mlp", action="store_true", help="skip the no-graph baseline")
    p.add_argument("--evaluate", action="store_true", help="then evaluate and print the table")
    a = p.parse_args(argv)
    from lab.packs.next_action.contracts.manifest import NextActionRunSpec
    from lab.packs.next_action.run import NextActionRun

    frames = Path(a.frames).resolve()
    run = NextActionRun.create(NextActionRunSpec(source="frames", frames_dir=str(frames), map=False))
    print(f"run {run.id}")
    try:
        fill_store(run)
        r = train(run, epochs=a.epochs, mlp=not a.no_mlp)
    finally:
        run.close()
    print(f"trained {r.epochs} epochs on {r.decision_points} decision points in {r.seconds:.1f} s "
          f"({r.seconds_per_epoch:.3f} s per epoch); model {r.model_hash}; loss {r.loss[0]:.4f} -> {r.loss[-1]:.4f}")
    if r.mlp_hash:
        print(f"no-graph baseline {r.mlp_hash} in {r.mlp_seconds:.1f} s")
    if a.evaluate:
        from lab.packs.next_action.model.evaluate import evaluate, load_evaluation, table

        evaluate(run)
        print(table(load_evaluation(run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
