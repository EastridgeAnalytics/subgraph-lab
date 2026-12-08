"""The GNN (page 09, "Learning", step 2): a value model over the training graph.

A heterogeneous GraphSAGE (`HeteroConv` of one `SAGEConv` per relation, the training graph made undirected) with
LAB_NEXT_ACTION_LAYERS layers of LAB_NEXT_ACTION_HIDDEN units gives every node a vector. Each node starts from its features in
`graphdata.hetero` (one-hot categories, a constant where there are none) projected to the hidden size, plus a learned
vector per catalogue node (product, firmware, issue, action, article): those nodes are shared by every conversation, so a
vector of their own is not a vector of a conversation. Customers, assets, conversations and turns get none: what they are
comes from their edges.

A decision point is scored by attaching it to the shared nodes it touches. Its state is the vectors of its customer
(whose devices and earlier conversations reach it through the graph), its detected issue and, once the view has looked
the device up, its asset, product and firmware, with the view's own numbers (step, questions, the bag of (action,
reaction) so far; `dataset.view_features`). The head reads the state, the action's own vector and the action's history
in this conversation (`dataset.pair_features`) and gives two numbers per action: its value, an estimate in [0, 1] of the
return of taking that action now and the conversation going on as the logs did; and its behaviour logit, how likely the
logged agent was to take it here. The policy masks what the view does not allow.

The score a policy ranks by (`score`) is value + LAB_NEXT_ACTION_DEPARTURE_PRICE * log(behaviour probability): the best policy under a
price on its divergence from the logged agent. The logs explore at random a little, so most alternatives at a state were
tried once or twice, if at all; a bare argmax of the value chases those few lucky draws (measured on the design seed: it
fell far below the logged agent). The price makes a rarely seen action win only on a clearly higher value.

With `layers = 0` the same model has no message passing: every vector is the node's own features and catalogue vector.
That is the plain-MLP baseline the evaluation sets beside it, so the difference between the two is what the graph adds.

The node vectors come from the core's `lab.gnn.encoder.HeteroEncoder` (page 10), with a learned vector for the
`CATALOGUE` labels; this model adds its head. The encoder is built first, as its modules were made first when they sat
here, so the same seed gives the same initial weights and the same trained model. The weights' names start `encoder.`,
so the same weights hash differently from before the move; `checkpoint.load` reads a file saved before it.

The model track owns this file.
"""
from __future__ import annotations

import torch
from torch import nn

from lab.gnn.encoder import HeteroEncoder
from lab.packs.next_action.contracts.graph import ACTION, ASSET, CUSTOMER, FIRMWARE, ISSUE, PRODUCT
from lab.packs.next_action.model.dataset import N_ACTIONS, PAIR_DIM, VIEW_DIM, Batch

CATALOGUE = ("Product", "Firmware", "Issue", "Action", "Article")  # labels with a learned vector per node
CONTEXT = (CUSTOMER, ISSUE, ASSET, PRODUCT, FIRMWARE, ACTION)  # node vectors a decision point reads, kept after training


def _key(edge_type) -> str:
    return "__".join(edge_type)


class NextActionGNN(nn.Module):
    """`forward(x_dict, edge_index_dict, batch) -> scores [batch, len(ACTION_IDS)]` in `ACTION_IDS` order.

    `metadata` is `(node_types, edge_types)` of the undirected training graph; `num_nodes` and `in_dims` per node type;
    `action_order[i]` is the Action node index of `ACTION_IDS[i]`."""

    def __init__(self, metadata: tuple, hidden: int, layers: int, n_actions: int = N_ACTIONS, *,
                 num_nodes: dict[str, int], in_dims: dict[str, int], action_order: list[int], dropout: float = 0.0):
        super().__init__()
        node_types, edge_types = metadata
        self.encoder = HeteroEncoder(node_types, edge_types, hidden, layers, num_nodes=num_nodes, in_dims=in_dims,
                                     learned=CATALOGUE)
        self.node_types, self.edge_types = self.encoder.node_types, self.encoder.edge_types
        self.hidden, self.layers, self.n_actions = hidden, layers, n_actions
        self.register_buffer("action_order", torch.tensor(action_order, dtype=torch.long))
        for t in CONTEXT:  # the node vectors of the whole training graph, filled by `freeze_context` after training
            self.register_buffer(f"ctx_{t}", torch.zeros(num_nodes[t], hidden))
        self.state = nn.Sequential(nn.Linear(5 * hidden + VIEW_DIM, hidden), nn.ReLU(), nn.Linear(hidden, hidden),
                                   nn.ReLU())
        self.q = nn.Sequential(nn.Linear(2 * hidden + PAIR_DIM, hidden), nn.ReLU(), nn.Linear(hidden, 2))
        self.drop = nn.Dropout(dropout)  # on the node vectors a decision point reads, while training only

    # ---- the graph -------------------------------------------------------------------------------------------------
    def encode_nodes(self, x_dict: dict, edge_index_dict: dict) -> dict[str, torch.Tensor]:
        return self.encoder.encode(x_dict, edge_index_dict)

    @torch.no_grad()
    def freeze_context(self, x_dict: dict, edge_index_dict: dict) -> None:
        """Keep the node vectors of the whole training graph, so a decision point is scored without the graph."""
        h = self.encode_nodes(x_dict, edge_index_dict)
        for t in CONTEXT:
            getattr(self, f"ctx_{t}").copy_(h[t])

    def context(self) -> dict[str, torch.Tensor]:
        return {t: getattr(self, f"ctx_{t}") for t in CONTEXT}

    # ---- the head --------------------------------------------------------------------------------------------------
    def outputs(self, h: dict[str, torch.Tensor], batch: Batch) -> torch.Tensor:
        """[B, A, 2]: the value logit, and the behaviour logit (how likely the logged agent was to take the action)."""
        parts = []
        for col, t in enumerate((CUSTOMER, ISSUE, ASSET, PRODUCT, FIRMWARE)):
            idx = batch.nodes[:, col]
            known = (idx >= 0).unsqueeze(1).to(h[t].dtype)
            parts.append(h[t][idx.clamp(min=0)] * known)  # an unknown node, or a device not looked up yet: zeros
        z = self.state(torch.cat([self.drop(torch.cat(parts, dim=1)), batch.view], dim=1))  # [B, H]
        actions = h[ACTION][self.action_order]  # [A, H] in ACTION_IDS order
        b, a = z.shape[0], actions.shape[0]
        pair = torch.cat([z.unsqueeze(1).expand(b, a, -1), actions.unsqueeze(0).expand(b, a, -1), batch.pair], dim=2)
        return self.q(pair)  # [B, A, 2]

    def logits(self, h: dict[str, torch.Tensor], batch: Batch) -> torch.Tensor:
        return self.outputs(h, batch)[..., 0]  # [B, A]

    def behaviour(self, h: dict[str, torch.Tensor], batch: Batch) -> torch.Tensor:
        """[B, A]: the logged agent's estimated choice probabilities over the allowed actions."""
        b = self.outputs(h, batch)[..., 1].masked_fill(~batch.allowed, float("-inf"))
        return torch.softmax(b, dim=1)

    def head(self, h: dict[str, torch.Tensor], batch: Batch) -> torch.Tensor:
        return torch.sigmoid(self.logits(h, batch))  # [B, A], each in [0, 1]

    def forward(self, x_dict: dict, edge_index_dict: dict, batch: Batch) -> torch.Tensor:
        return self.head(self.encode_nodes(x_dict, edge_index_dict), batch)

    def score(self, batch: Batch, temperature: float = 0.0) -> torch.Tensor:
        """Scores from the kept context: what a policy and a recommendation use. The estimated return of each action
        plus `temperature * log` of the logged agent's estimated probability of taking it: the best policy whose
        departure from the logged agent costs `temperature` per nat of KL divergence. An action the logs almost never
        show here needs a much higher estimated return to be chosen; one they often show needs only a little more."""
        out = self.outputs(self.context(), batch)
        value = torch.sigmoid(out[..., 0])
        if temperature:
            b = torch.log_softmax(out[..., 1].masked_fill(~batch.allowed, float("-inf")), dim=1)
            value = value + temperature * b.clamp(min=-30.0)
        return value
