"""The lookup-table baseline (page 09, "Learning", step 5): what a model has to beat to be worth a GNN.

Page 09: "A table from (detected issue, step, last action, last reaction) to the allowed action with the best mean
inverse-propensity-weighted return among the training decision points, with at least 5 of them; else the logged agent's
rule. It implements `Policy`."

The return is the one the model learns (`dataset.decision_points`), weighted by min(1 / propensity, 10) and
self-normalised. The logged agent's rule is its plan without exploration.

The model track owns this file.
"""
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from lab.packs.next_action.contracts.graph import ACTION_IDS

if TYPE_CHECKING:
    from lab.packs.next_action.contracts.sim import AgentView
    from lab.packs.next_action.model.dataset import DecisionPoints

MIN_SUPPORT = 5
PROPENSITY_CLIP = 10.0


def table_key(view: AgentView) -> tuple[str, int, str, str]:
    last = view.history[-1] if view.history else None
    return (view.detected_issue, view.step, last.action_id if last else "", last.reaction if last else "")


class LookupPolicy:
    name = "lookup"

    def __init__(self, table: dict[tuple, dict[str, tuple[float, int]]]):
        self.table = table  # key -> action -> (mean weighted return, support)
        from lab.packs.next_action.sim.policies import LoggedPolicy

        self._rule = LoggedPolicy(exploration=0.0)

    @classmethod
    def fit(cls, points: DecisionPoints) -> LookupPolicy:
        sums: dict[tuple, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, 0]))
        f = points.frame
        for view, action, propensity, reward in zip(points.views, f["action_id"], f["propensity"], f["reward"],
                                                     strict=True):
            w = min(1.0 / max(propensity, 1e-6), PROPENSITY_CLIP)
            cell = sums[table_key(view)][action]
            cell[0] += w * reward
            cell[1] += w
            cell[2] += 1
        table = {k: {a: (c[0] / c[1], int(c[2])) for a, c in acts.items()} for k, acts in sums.items()}
        return cls(table)

    def choose(self, view: AgentView) -> str:
        cells = self.table.get(table_key(view), {})
        best, best_value = None, float("-inf")
        for a in ACTION_IDS:  # ties go to the earlier action in the catalogue
            if a in view.allowed and a in cells and cells[a][1] >= MIN_SUPPORT and cells[a][0] > best_value:
                best, best_value = a, cells[a][0]
        return best if best is not None else self._rule.choose(view)
