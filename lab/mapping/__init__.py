"""Maps as a capability of the lab (page 10, "Maps"): node embeddings over any heterogeneous graph (`embed`), UMAP
reductions (`reduce`), HDBSCAN clusters (`cluster`), the cluster tree (`tree`), a 2-D layout a viewer can read
(`layout`), and one entry point that does them in order (`pipeline.map_points`).

Generic: every function takes its numbers as arguments, reads no setting and names no example. An example builds the
vectors it maps and describes the clusters it gets back. scikit-learn and umap-learn are default dependencies
(decision 74) and load inside the functions that use them, never when this package is imported.
"""
