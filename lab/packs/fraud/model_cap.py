"""A model example's size cap: count the slice's accounts before building any graph, and over the cap write no output
and say why.

`if over_cap(run, keys, "lpformer", cap): return 0` is the whole check in an example. Over the cap it removes the
model's old output, `artifacts/models/<model>.parquet`, so nothing reads a file an earlier call left, and writes one
sentence with both numbers to `artifacts/models/<model>.skipped`, "The <model> model did not run: <count> accounts
is more than its cap of <cap>.", where the count is the slice's, or the run store's when there is no slice. Under the
cap it removes an old `.skipped`, so a reason never outlives the call that gave it.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from lab.packs.fraud.adapters import reads

if TYPE_CHECKING:
    from lab.packs.fraud.run import Run


def over_cap(run: Run, keys: list[str] | None, model: str, cap: int) -> bool:
    """True when the slice `keys` (None: every account in the run store) has more than `cap` accounts.

    The keys are counted as given; with no slice, one read of the account keys. Nothing else is read.
    """
    count = len(set(keys)) if keys is not None else reads.accounts(run).height
    folder = run.paths.artifacts / "models"
    note = folder / f"{model}.skipped"
    if count <= cap:
        note.unlink(missing_ok=True)
        return False
    (folder / f"{model}.parquet").unlink(missing_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    note.write_text(f"The {model} model did not run: {count:,} accounts is more than its cap of {cap:,}.\n",
                    encoding="utf-8")
    return True
