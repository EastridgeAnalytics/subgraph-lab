"""The conversation map, part B (page 09, "The map"): one vector per conversation from its subgraph (`pool.py`), mapped by
the core's `lab.mapping` (page 10: UMAP, HDBSCAN, the cluster tree, the spread 2-D picture), a summary for every kept tree
node, and the two frozen map tables in the run's artifacts, which the write-back stages as `map_*` properties on every
conversation and a `MapCluster` per tree node (`writeback/tables.py`). The map track owns this package. scikit-learn and umap-learn are default dependencies
(decision 74) and are imported inside functions, never at import time (decision 58).
"""
