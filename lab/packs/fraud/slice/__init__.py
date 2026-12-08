"""Find (page 02): the first pass, the search slice, the estimate.

`first_pass` and `estimate` are functions named like their modules, so they are not re-exported here (the package
would shadow its own submodules): import them as `lab.packs.fraud.slice.first_pass.first_pass` and
`lab.packs.fraud.slice.estimate.estimate`. See lab/packs/fraud/run.py for the facade.
"""
from lab.packs.fraud.slice.estimate import estimate_pull
from lab.packs.fraud.slice.search import FirstPassNotRun, SliceOverCap, current_slice, search_slice
from lab.packs.fraud.slice.summaries import account_summaries

__all__ = [
    "FirstPassNotRun",
    "SliceOverCap",
    "account_summaries",
    "current_slice",
    "estimate_pull",
    "search_slice",
]
