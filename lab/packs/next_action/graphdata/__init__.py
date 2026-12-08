"""The way in (page 09, "Relate at each step"): the conversation graph from Neo4j into a run's Relate store (`pull`), or
from the generator's frames (`store.build_store`); the graph read back from Relate as frames (`frames.read_graph`) and as
a PyG `HeteroData` (`hetero.to_hetero`). The data track owns this package after wave 0.
"""
