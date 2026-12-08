"""subgraph-lab. `import lab; r = lab.run(); r.stage(df); r.push()` is the whole public surface for examples.

`lab.Run` and `lab.run` are the default pack's (`lab.packs`; the fraud example's `lab.packs.fraud.run`), looked up when
first used, so importing the lab loads no pack.
"""
import os

os.environ.setdefault("DO_NOT_TRACK", "1")

__version__ = "0.1.0"
__all__ = ["Run", "run", "__version__"]


def __getattr__(name: str):
    if name in ("Run", "run"):
        from lab.packs import default_hook

        return default_hook("run", name)
    raise AttributeError(f"module 'lab' has no attribute {name!r}")
