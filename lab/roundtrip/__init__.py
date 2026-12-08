"""The round trip's generic mechanics: pull into a fresh store, stage, the dry run and the ledger, push and its Bolt
fallback, and the reads behind a delta. A pack gives them its labels, keys and shapes. The fraud example's halves are
in `lab.packs.fraud.roundtrip`, the next-best-action pack's in `lab.packs.next_action`.

The functions live in the submodules (`lab.roundtrip.pull.fetch`, `lab.roundtrip.push.relate_call`,
`lab.roundtrip.ledger.fresh`, ...). Only the errors and the loader are re-exported here.
"""
from lab.common.errors import NothingStaged
from lab.roundtrip.delta import DeltaError
from lab.roundtrip.loader import LoadError, LoadStats, load_rows
from lab.roundtrip.pull import PullError, PullResult, StoreNotEmpty
from lab.roundtrip.push import PushError, PushNotConfirmed
from lab.roundtrip.retract import RetractNotConfirmed
from lab.roundtrip.stage import StagedError

__all__ = [
    "DeltaError", "LoadError", "LoadStats", "load_rows", "NothingStaged", "PullError", "PullResult", "PushError",
    "PushNotConfirmed", "RetractNotConfirmed", "StagedError", "StoreNotEmpty",
]
