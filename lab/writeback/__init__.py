"""The write-back engine: any example's results back to the master graph through Relate, driven by a spec it supplies
(pages 01 and 09; decisions 32, 35, 37, 50, 54, 60 and 61).

An example describes what it writes (`spec.py`: property targets on the customer's nodes, nodes of its own labels,
relationships between keyed nodes, a run marker) and stages tables of each kind. The engine does the rest the same way
for every example: the push store and its constraints, `relate push --dry-run` and the review a person reads, the
person-confirms gate, `relate push` with the marker last, the ledger and the resume, the Bolt fallback only when the
Query API cannot be reached, and a retract by run id that leaves the master graph as it was.

| Module | What is in it |
|---|---|
| `spec.py` | `WritebackSpec` and its primitives (`PropertyTarget`, `OwnNode`, `Relationship` with its two `End`s, `RunMarker`), the checks on a spec, and what is derived from it |
| `common.py` | `WritebackRun`, what the engine needs of a run; the errors, each on a base in `lab.common.errors`; `require_fresh_review` |
| `stage.py` | `stage(run, spec, kind, df)`, one table of a kind into the push store; `staged_counts`; `relationship_key` |
| `review.py` | `preview(run, spec)`, the dry run and the master graph's side of it, as a `Review` |
| `push.py` | `request(run, spec, confirm)` (an agent asks), `apply(run, spec, confirm)` (a person confirmed), the marker last, the Bolt fallback |
| `retract.py` | `retract(run, spec, confirm)`, one run's writes off the master graph by its id, over Bolt |

The spec's types and the errors are importable from here; the functions from their modules, as
`from lab.writeback import push, review, stage` then `stage.stage(...)`, so a module and its main function never share
a name on the package. The engine names no example's labels and imports no pack. It builds on `lab.roundtrip` (the
loader, the staged-table checks, the dry run, the ledger, `relate_call`, `bolt_nodes`, the delta's reads) and returns
the lab's `PushResult`.
"""
from __future__ import annotations

from lab.writeback.common import (
    NothingStaged,
    ReviewNeeded,
    WritebackError,
    WritebackNotConfirmed,
    WritebackRetractNotConfirmed,
    WritebackRun,
)
from lab.writeback.spec import End, OwnNode, PropertyTarget, Relationship, RunMarker, SpecError, WritebackSpec

__all__ = [
    "End", "NothingStaged", "OwnNode", "PropertyTarget", "Relationship", "ReviewNeeded", "RunMarker", "SpecError",
    "WritebackError", "WritebackNotConfirmed", "WritebackRetractNotConfirmed", "WritebackRun", "WritebackSpec",
]
