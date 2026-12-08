"""Decision points (page 09, "Learning", step 1), and how a view becomes the numbers a model reads.

Every logged turn is a decision point: the `AgentView` just before it (rebuilt from the turns before, the detected issue,
the customer, the device once looked up, the action mask the simulator applies), the action the logged agent took, its
propensity, and the return. Only conversations whose split is `train` go into training. Test and holdout decision points
are built the same way for evaluation and recommendations, and never trained on.

The return. The conversation's observable `quality` / 100, credited to every decision in it: the outcome's value (resolved
1.0, a hand-off policy required 0.9, defeat 0.3 or less) less the penalties for turns past the free ones, extra questions
and repeats, which a help desk can see. `GAMMA` would discount it per later turn; it is 1, because quality already
charges for length, and on the design seed a discount of 0.95 taught the model to skip the setup questions the decoy
needs. The answer key never enters: not the cause, the pattern, the best path or `quality_oracle`.

Everything here reads the graph the run pulled (`graphdata.frames.GraphFrames`), never the generator's Parquet.

The model track owns this file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import polars as pl

from lab.packs.next_action.contracts.graph import (
    ACTION,
    ACTION_IDS,
    ASSET,
    CONVERSATION,
    CUSTOMER,
    FIRMWARE,
    ISSUE,
    PRODUCT,
    TURN,
)
from lab.packs.next_action.contracts.sim import AgentView, DeviceView, ViewTurn

if TYPE_CHECKING:
    import torch

    from lab.packs.next_action.graphdata.frames import GraphFrames

GAMMA = 1.0  # the discount per turn after a decision: none (see above)
PRIOR_DAYS = 30  # prior_contacts counts the customer's conversations this many days before (page 09, "Policies")
REACTIONS = ("helped", "neutral", "unhelpful")
N_ACTIONS = len(ACTION_IDS)
A_INDEX = {a: i for i, a in enumerate(ACTION_IDS)}
VIEW_DIM = 9 + N_ACTIONS * len(REACTIONS)  # see `view_features`
PAIR_DIM = 5  # see `pair_features`


def _ts(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@dataclass
class DecisionPoints:
    frame: pl.DataFrame  # conversation_id, step, turn_id, action_id, propensity, reward, split, reaction (to the action)
    views: list[AgentView]  # one per row of `frame`, same order


@dataclass
class _Conv:
    customer_id: str
    issue: str
    asset_id: str | None
    started_at: str
    split: str
    quality: float
    turns: list[tuple[str, str, str, float]] = field(default_factory=list)  # turn_id, action_id, reaction, propensity


class GraphIndex:
    """The graph's frames indexed for building views: one pass over the frames, then a view per (conversation, step)."""

    def __init__(self, graph: GraphFrames):
        g = graph
        conv = g.nodes[CONVERSATION]
        customer_of = dict(g.rels["STARTED"].select("end", "start").iter_rows())
        issue_of = dict(g.rels["DETECTED_AS"].select("start", "end").iter_rows())
        asset_of = dict(g.rels["ABOUT_ASSET"].select("start", "end").iter_rows())
        self.convs: dict[str, _Conv] = {}
        for cid, started, split, quality in conv.select("conversation_id", "started_at", "split", "quality").iter_rows():
            self.convs[cid] = _Conv(customer_id=customer_of[cid], issue=issue_of[cid], asset_id=asset_of.get(cid),
                                    started_at=started, split=split, quality=float(quality or 0.0))
        turn = g.nodes[TURN].select("turn_id", "index", "reaction", "propensity")
        action_of = dict(g.rels["TOOK"].select("start", "end").iter_rows())
        conv_of = dict(g.rels["HAS_TURN"].select("end", "start").iter_rows())
        rows = sorted(turn.iter_rows(), key=lambda r: (conv_of[r[0]], r[1]))
        for tid, _index, reaction, propensity in rows:
            self.convs[conv_of[tid]].turns.append((tid, action_of[tid], reaction, float(propensity)))
        self.starts: dict[str, list[datetime]] = {}
        for c in sorted(self.convs.values(), key=lambda c: c.started_at):
            self.starts.setdefault(c.customer_id, []).append(_ts(c.started_at))
        products = {r["product_id"]: r for r in g.nodes[PRODUCT].to_dicts()}
        firmware = {r["firmware_id"]: r for r in g.nodes[FIRMWARE].to_dicts()}
        model_of = dict(g.rels["IS_MODEL"].iter_rows())
        fw_of = dict(g.rels["RUNS_FIRMWARE"].iter_rows())
        self.device: dict[str, DeviceView] = {}
        for aid, pid in model_of.items():
            p, f = products[pid], firmware.get(fw_of.get(aid, ""), {})
            self.device[aid] = DeviceView(product_id=pid, family=p["family"], model_code=p["model_code"],
                                          firmware_version=f.get("version", ""))

    def prior_contacts(self, conversation_id: str) -> int:
        c = self.convs[conversation_id]
        t = _ts(c.started_at)
        return sum(1 for p in self.starts[c.customer_id] if timedelta(0) < t - p <= timedelta(days=PRIOR_DAYS))

    def view(self, conversation_id: str, step: int) -> AgentView:
        if conversation_id not in self.convs:
            raise ValueError(f"no conversation {conversation_id} in the run's graph")
        c = self.convs[conversation_id]
        if not 0 <= step < len(c.turns):
            raise ValueError(f"conversation {conversation_id} has decisions at steps 0 to {len(c.turns) - 1}, "
                             f"not {step}")
        history = [ViewTurn(action_id=a, reaction=r) for _, a, r, _ in c.turns[:step]]
        state = state_from_history(history)
        device = self.device.get(c.asset_id) if state.looked_up and c.asset_id else None
        return AgentView(conversation_id=conversation_id, step=step, detected_issue=c.issue,
                         customer_id=c.customer_id, prior_contacts=self.prior_contacts(conversation_id),
                         device=device, history=history, allowed=_allowed(state))

    def conversations(self, split: str | None = None) -> list[str]:
        return sorted(cid for cid, c in self.convs.items() if split is None or c.split == split)


def state_from_history(history: list[ViewTurn]):
    """The simulator's state as far as the view shows it (`sim.simulator.state_from_history`, the simulator's own)."""
    from lab.packs.next_action.sim.simulator import state_from_history as rebuild

    return rebuild(history)


def _allowed(state) -> list[str]:
    from lab.packs.next_action.sim.simulator import allowed_actions

    return allowed_actions(state)


_INDEX_CACHE: dict[int, tuple[Any, GraphIndex]] = {}


def index_of(graph: GraphFrames) -> GraphIndex:
    """One `GraphIndex` per graph object, kept while the graph lives."""
    hit = _INDEX_CACHE.get(id(graph))
    if hit is not None and hit[0] is graph:
        return hit[1]
    gi = GraphIndex(graph)
    _INDEX_CACHE.clear()
    _INDEX_CACHE[id(graph)] = (graph, gi)
    return gi


def decision_points(graph: GraphFrames, split: str) -> DecisionPoints:
    """The decision points of every conversation whose `split` property is `split`, read from the graph the run pulled."""
    gi = index_of(graph)
    rows, views = [], []
    for cid in gi.conversations(split):
        c = gi.convs[cid]
        n = len(c.turns)
        for step, (tid, action, reaction, propensity) in enumerate(c.turns):
            views.append(gi.view(cid, step))
            rows.append({"conversation_id": cid, "step": step, "turn_id": tid, "action_id": action,
                         "propensity": propensity, "reward": c.quality / 100.0 * GAMMA ** (n - step - 1),
                         "split": c.split, "reaction": reaction})
    schema = {"conversation_id": pl.String, "step": pl.Int64, "turn_id": pl.String, "action_id": pl.String,
              "propensity": pl.Float64, "reward": pl.Float64, "split": pl.String, "reaction": pl.String}
    return DecisionPoints(frame=pl.DataFrame(rows, schema=schema, orient="row"), views=views)


def view_at(graph: GraphFrames, conversation_id: str, step: int) -> AgentView:
    """The `AgentView` before turn `step + 1` of a logged conversation, with the action mask the simulator would apply."""
    return index_of(graph).view(conversation_id, step)


# ---- the shared nodes a decision point touches, and its own numbers ------------------------------------------------
@dataclass
class Vocab:
    """What turns a view into node indices of the training graph: the node keys per label (index order), each
    customer's registered devices, and the firmware id of a (product, version). Saved with the checkpoint, so a live view
    is scored without the run store."""

    keys: dict[str, list[str]]
    assets_of: dict[str, list[list[str]]]  # customer_id -> [[asset_id, product_id, firmware version], ...]
    firmware_of: dict[str, str]  # "product_id|version" -> firmware_id

    def __post_init__(self) -> None:
        self.index = {label: {k: i for i, k in enumerate(keys)} for label, keys in self.keys.items()}

    @classmethod
    def build(cls, graph: GraphFrames, keys: dict[str, list[str]]) -> Vocab:
        g = graph
        model_of = dict(g.rels["IS_MODEL"].iter_rows())
        fw_of = dict(g.rels["RUNS_FIRMWARE"].iter_rows())
        version = dict(g.nodes[FIRMWARE].select("firmware_id", "version").iter_rows())
        fw_product = dict(g.nodes[FIRMWARE].select("firmware_id", "product_id").iter_rows())
        assets_of: dict[str, list[list[str]]] = {}
        for cust, aid in sorted(g.rels["OWNS"].iter_rows()):
            assets_of.setdefault(cust, []).append([aid, model_of.get(aid, ""), version.get(fw_of.get(aid, ""), "")])
        firmware_of = {f"{fw_product[f]}|{v}": f for f, v in version.items()}
        keep = (CUSTOMER, ASSET, PRODUCT, FIRMWARE, ISSUE, ACTION)
        return cls(keys={k: list(keys[k]) for k in keep}, assets_of=assets_of, firmware_of=firmware_of)

    def to_dict(self) -> dict[str, Any]:
        return {"keys": self.keys, "assets_of": self.assets_of, "firmware_of": self.firmware_of}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Vocab:
        return cls(keys=d["keys"], assets_of=d["assets_of"], firmware_of=d["firmware_of"])

    def nodes_of(self, view: AgentView) -> tuple[int, int, int, int, int]:
        """(customer, issue, asset, product, firmware) indices, -1 where unknown. The device's nodes only once the view
        has looked it up: before that the agent does not know which device the conversation is about."""
        cust = self.index[CUSTOMER].get(view.customer_id, -1)
        issue = self.index[ISSUE].get(view.detected_issue, -1)
        asset = product = firmware = -1
        if view.device is not None:
            d = view.device
            product = self.index[PRODUCT].get(d.product_id, -1)
            fid = self.firmware_of.get(f"{d.product_id}|{d.firmware_version}")
            firmware = self.index[FIRMWARE].get(fid, -1) if fid else -1
            for aid, pid, ver in self.assets_of.get(view.customer_id, []):
                if pid == d.product_id and ver == d.firmware_version:
                    asset = self.index[ASSET].get(aid, -1)
                    break
        return cust, issue, asset, product, firmware


def view_features(view: AgentView) -> list[float]:
    """The view's own numbers: step, questions, looked up, prior contacts, the last reaction, whether this is the first
    decision, unhelpful steps so far, and the bag of (action, reaction) so far."""
    h = view.history
    questions = sum(1 for t in h if t.action_id == "ask_clarifying")
    last = h[-1].reaction if h else None
    out = [min(view.step, 12) / 12, questions / 3, float(view.device is not None), min(view.prior_contacts, 3) / 3,
           *(float(last == r) for r in REACTIONS), float(not h), min(sum(t.reaction == "unhelpful" for t in h), 4) / 4]
    bag = [0.0] * (N_ACTIONS * len(REACTIONS))
    for t in h:
        if t.action_id in A_INDEX and t.reaction in REACTIONS:
            i = A_INDEX[t.action_id] * len(REACTIONS) + REACTIONS.index(t.reaction)
            bag[i] = min(bag[i] + 0.5, 1.0)
    return out + bag


def pair_features(view: AgentView) -> list[list[float]]:
    """Per action, in `ACTION_IDS` order: how often it was taken (0, 1, 2+), the reaction the last time, whether it was
    the last action."""
    out = []
    last_action = view.history[-1].action_id if view.history else None
    for a in ACTION_IDS:
        mine = [t.reaction for t in view.history if t.action_id == a]
        r = mine[-1] if mine else None
        out.append([min(len(mine), 2) / 2, *(float(r == x) for x in REACTIONS), float(a == last_action)])
    return out


@dataclass
class Batch:
    """A batch of decision points as tensors. `nodes` columns: customer, issue, asset, product, firmware (-1 unknown)."""

    nodes: torch.Tensor  # [B, 5] long
    view: torch.Tensor  # [B, VIEW_DIM]
    pair: torch.Tensor  # [B, N_ACTIONS, PAIR_DIM]
    allowed: torch.Tensor  # [B, N_ACTIONS] bool

    def take(self, idx: torch.Tensor) -> Batch:
        return Batch(self.nodes[idx], self.view[idx], self.pair[idx], self.allowed[idx])

    def __len__(self) -> int:
        return int(self.nodes.shape[0])


def encode(views: list[AgentView], vocab: Vocab) -> Batch:
    import torch

    nodes = torch.tensor([vocab.nodes_of(v) for v in views], dtype=torch.long).reshape(len(views), 5)
    view = torch.tensor([view_features(v) for v in views], dtype=torch.float32).reshape(len(views), VIEW_DIM)
    pair = torch.tensor([pair_features(v) for v in views], dtype=torch.float32).reshape(len(views), N_ACTIONS, PAIR_DIM)
    allowed = torch.tensor([[a in v.allowed for a in ACTION_IDS] for v in views], dtype=torch.bool)
    return Batch(nodes=nodes, view=view, pair=pair, allowed=allowed.reshape(len(views), N_ACTIONS))
