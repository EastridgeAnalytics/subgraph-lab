"""Graph neural networks as a capability of the lab (page 10, "GNNs"): node frames and relationship frames as PyTorch
Geometric tensors (`graph`), a heterogeneous GraphSAGE encoder (`encoder`), and saved weights with a content hash
(`checkpoint`). Generic: every function takes its labels, keys, sizes and file names as arguments, reads no setting and
names no example. An example builds its own head on the encoder and its own features on the graph.

Nothing is imported here, so `import lab.gnn.checkpoint` does not load PyTorch Geometric.
"""
