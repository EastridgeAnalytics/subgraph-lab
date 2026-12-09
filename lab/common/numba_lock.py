"""One lock for the lab's calls into numba's parallel code, so two threads never run them at the same time.

The lab's server runs the default pack's runs one at a time in its worker thread, and a pack can run its own runs in
threads of their own, so two runs can be in numba at once. Two calls hold it today: the LPFormer example's PageRank
(PyG's `get_ppr`, reached through `LPFormer.calc_sparse_ppr`) and the map's UMAP fit (`lab.mapping.reduce`).

Without it, on Linux in CI's uv image, where numba runs parallel code on its `workqueue` threading layer, two threads
calling PageRank at once ended the whole process, and so did one thread in UMAP's fit while another ran PageRank:
"Numba workqueue threading layer is terminating: Concurrent access has been detected", exit code 134, in each of two
processes per case. On Windows numba used its `omp` threading layer, and both cases finished. With the lock both
cases finished on Linux too.

A caller holds it around the one call and nothing more, never around a whole training loop:

    with NUMBA_LOCK:
        ppr = model.calc_sparse_ppr(edge_index, num_nodes, eps=eps)
"""
from __future__ import annotations

import threading

NUMBA_LOCK = threading.Lock()
