"""The next-best-action pack (page 09): a help-desk conversation agent's logs as a graph, mapped into failure clusters and
learned from, beside the fraud example and off unless `LAB_PACKS=fraud,next_action` turns it on (decision 57).

| Package | Owner after wave 0 | What it holds |
|---|---|---|
| `contracts/` | the director | graph schema, frames, simulator models, staged shapes, routes and tools, the run manifest |
| `sim/` | the data track | the simulator and generator (a stub in wave 0), the seed loader |
| `graphdata/` | the data track | `relate pull`, the run store from frames, the graph read from Relate, `HeteroData` |
| `mapping/` | the map track | the conversation vector (pooling), the map step on the core's `lab.mapping` (page 10), a summary per tree node, the two map tables |
| `writeback/` | the joiner | the pack's spec for the lab's write-back engine (`lab/writeback`), the staged tables from the run's artifacts, and the doors to its review, push and retract |
| `model/` | the model track | decision points, the GNN, training, evaluation, baseline, recommendations |
| `api/`, `pipeline.py`, `run.py`, `__main__.py` | the director | routes and tools, the step order, the run folder, the CLI |

Nothing here imports scikit-learn or umap-learn at import time: they are default dependencies (decision 74) and load inside the functions that use them.
"""
