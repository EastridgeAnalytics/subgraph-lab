"""What the fraud example's routes and MCP tools do (page 06). Each is thin: check, call the example's own function,
shape the answer.

The functions that do the work are elsewhere (`lab.packs.fraud.pipeline`, `lab.packs.fraud.slice`,
`lab.packs.fraud.roundtrip`, `lab.packs.fraud.scoring`); nothing here is a second version of any of them. The shell they
stand on (the run id check, opening a run, the manifests, the push) is the core's, `lab.api.ops`, whose rules hold
here: a run id is checked before it touches a path, and work that writes to a run claims it with `worker.exclusive`
first. Routes and tools both come through here, so a person and an agent get the same answer and the same refusal.
"""
from __future__ import annotations

from lab.api.errors import ApiError, NotFound, NotReady
from lab.api.ops import LabState, check_run_id, load_run, view_run
from lab.common.store import newest_run_with
from lab.contracts.api import RunStarted
from lab.contracts.manifest import StepStatus
from lab.packs.fraud.api import results
from lab.packs.fraud.contracts.api import (
    DispositionRequest,
    DispositionResult,
    Review,
    SliceEstimate,
    SliceRequest,
)
from lab.packs.fraud.contracts.recipe import Recipe
from lab.packs.fraud.contracts.tools import (
    DescribeIn,
    DescribeOut,
    EgressIn,
    EgressOut,
    ExplainOut,
    GraphDiffIn,
    GraphDiffOut,
    ScoreOut,
    SearchSliceIn,
)
from lab.packs.fraud.run import Run


# ---- runs ------------------------------------------------------------------------------------------------------
def start_run(state: LabState, recipe: Recipe) -> RunStarted:
    """Create the run and queue it: it returns before anything runs."""
    run = Run.create(recipe)
    state.worker.submit(run.id)
    return RunStarted(run_id=run.id)


def slice_run(state: LabState, request: SliceRequest) -> RunStarted:
    """The Slice screen's run: its recipe, with the request's `pull` and `search` laid over it. Always a new run; a
    search slices that run's own store after its first pass (decision 31)."""
    update = {}
    if request.pull is not None:
        update["pull"] = request.pull
    if request.search is not None:
        update["search"] = request.search
    return start_run(state, request.recipe.model_copy(update=update))


# ---- the slice ---------------------------------------------------------------------------------------------------
def slice_estimate(state: LabState, request: SliceRequest) -> SliceEstimate:
    """`lab.packs.fraud.slice.estimate.estimate`. A search slices a run store and records itself on that run's manifest,
    so the run it will use is named first and claimed, and the estimate is asked for that run."""
    from lab.packs.fraud.slice.estimate import estimate

    if (request.search or request.recipe.search) is None:
        return estimate(request)  # a pull estimate reads the master graph only
    run_id = check_run_id(request.run_id) if request.run_id else newest_run_with("first_pass")
    if run_id is None:
        return estimate(request)  # no run to search yet: it says to pull a schema slice first
    with state.worker.exclusive(run_id):
        run = load_run(run_id)
        try:
            return estimate(request.model_copy(update={"run_id": run_id}))
        finally:
            run.close()


# ---- review and decisions ----------------------------------------------------------------------------------------
def review(state: LabState, run_id: str) -> Review:
    check_run_id(run_id)
    with state.worker.exclusive(run_id):
        run = load_run(run_id)
        try:
            return run.preview_push()
        finally:
            run.close()


def disposition(state: LabState, run_id: str, request: DispositionRequest) -> DispositionResult:
    from lab.packs.fraud.roundtrip.stage import stage_disposition

    if not request.by.strip():
        raise ApiError(422, "a disposition records who made it: `by` is empty")
    check_run_id(run_id)
    with state.worker.exclusive(run_id):
        run = load_run(run_id)
        try:
            stage_disposition(run, request.kind, request.key, request.disposition, request.by)
        except ValueError as e:
            if str(e).startswith("no staged"):
                raise NotFound(str(e)) from e
            raise
        finally:
            run.close()
    return DispositionResult(ok=True, staged=True)


# ---- the tools that act on a run ---------------------------------------------------------------------------------
def egress(state: LabState, request: EgressIn) -> EgressOut:
    """A fresh run, pulled now: what the `egress` tool does. The REST routes queue the whole run instead.

    When the recipe asks for the first pass (it lists node2vec, or has a search) the first pass runs too: no tool runs it,
    and `search_slice` needs it (decision 31).
    """
    from lab.packs.fraud.pipeline import wanted

    recipe = request.recipe if request.pull is None else request.recipe.model_copy(update={"pull": request.pull})
    run = Run.create(recipe)
    until = "first_pass" if "first_pass" in wanted(run) else "pull"
    run.close()
    state.worker.submit(run.id, until=until)  # decision 38: queued, answered at once; run_status follows it
    return EgressOut(run_id=run.id, status="queued")


def search_slice(state: LabState, request: SearchSliceIn) -> SliceEstimate:
    from lab.packs.fraud.slice.search import search_slice as search

    check_run_id(request.run_id)
    with state.worker.exclusive(request.run_id):
        run = load_run(request.run_id)
        try:
            return search(run, request.search)
        finally:
            run.close()


def score(state: LabState, run_id: str) -> ScoreOut:
    check_run_id(run_id)
    with state.worker.exclusive(run_id):
        run = load_run(run_id)
        try:
            if run.manifest.step("pull").status is not StepStatus.DONE:
                raise NotReady(f"run {run_id} has not been pulled: run egress first")
            manifest = run.manifest
        finally:
            run.close()
    state.worker.submit(run_id, until="score")  # decision 38: queued, answered at once; run_status follows it
    return ScoreOut(run_id=run_id, status="queued", manifest=manifest)


def explain(run_id: str, key: str) -> ExplainOut:
    return results.explain(view_run(run_id), key)


def describe(state: LabState, request: DescribeIn) -> DescribeOut:
    """Store a summary an agent wrote, after the summaries' own checks. Those are track 3b's; until they exist this says
    so and stores nothing, rather than storing text no check has seen."""
    import importlib

    view_run(request.run_id)
    try:
        summaries = importlib.import_module("lab.packs.fraud.summaries")
    except ModuleNotFoundError:  # pragma: no cover (the package is in the tree; its contents are what is missing)
        summaries = None
    hook = getattr(summaries, "describe", None)
    if hook is None:
        raise NotReady(
            "describe_alert is not available yet: it stores a summary only after the checks on numbers, members and "
            "wording, and those arrive with the summaries step (track 3b). Nothing was stored."
        )
    with state.worker.exclusive(request.run_id):
        run = load_run(request.run_id)
        try:
            summary = hook(run, request.key, request.text)
        finally:
            run.close()
    # The hook stores and returns a Summary: the agent's text when every check passed (source "agent"), else the
    # template with `failed_reason`. The tool's contract says which happened.
    return DescribeOut(stored=summary.source == "agent", summary=summary)


def graph_diff(request: GraphDiffIn) -> GraphDiffOut:
    return results.graph_diff(view_run(request.run_a), view_run(request.run_b))
