"""The core's adapter: the table adapter, any Cypher on a run store as a Polars frame through Arrow (page 03). The
fraud example's adapters (a PyTorch Geometric object, a TGB event stream, a NetworkX graph, a series frame) are
`lab.packs.fraud.adapters`."""
from lab.adapters.tabular import table

__all__ = ["table"]
