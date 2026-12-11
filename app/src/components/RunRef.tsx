// Which run a screen is about, for the four screens that follow one run: Run, Results, Review and push, Timeline.
// One rule (decision 55): `?run=` in the address, then the run this browser last used (the run context), then the
// lab's list, where Results and Timeline take the newest finished run and Run the newest run of any state. Review and
// push never takes one from the list: a push is only ever on a run a person chose. Whichever run is on screen becomes
// the current run, and the address always names it. The id goes into API paths, so one that is not a plain id is refused.
import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { RunManifest, RunsList, StepStatus } from "../api/types";
import { useRunContext } from "../state/run";
import { formatInt } from "./format";
import { formatWhen } from "./score";
import { Button, Notice } from "./ui";
import { useLoad, type Loaded } from "./useLoad";

// Starts with a letter or digit and holds only letters, digits, dots, dashes and underscores: never a path.
const RUN_ID = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;

/** The screens that follow one run, by their path. */
export type RunScreen = "/run" | "/results" | "/review" | "/timeline";
export const RUN_SCREENS: readonly string[] = ["/run", "/results", "/review", "/timeline"] satisfies RunScreen[];

// The run a screen with no run takes from the lab's list, which comes newest first. Null: it waits for a person.
const PICK: Record<RunScreen, ((run: RunManifest) => boolean) | null> = {
  "/run": () => true, // the progress screen: the newest run, whatever its state
  "/results": (run) => run.status === "done",
  "/timeline": (run) => run.status === "done",
  "/review": null, // a push is only ever on a run a person chose
};

// When the app picked the run itself, the address says which run and router state says it was picked, so a copied
// link opens the run as an ordinary choice. History keeps router state across a reload, so the flag is this page
// load's token: after a reload the run opens as an ordinary choice too.
const THIS_LOAD = Math.random().toString(36).slice(2);
const pickedState = { picked: THIS_LOAD };
const isPicked = (state: unknown) => (state as { picked?: unknown } | null)?.picked === THIS_LOAD;

/** The address's search with `run` first, then every other parameter as it was (`mock`, `community`), minus any old `run`. */
const searchWithRun = (params: URLSearchParams, runId: string) =>
  `?${new URLSearchParams([["run", runId], ...[...params].filter(([k]) => k !== "run")]).toString()}`;

export interface RunRef {
  /** The run to show, or null when there is none or the id is not valid. */
  runId: string | null;
  /** True when something was given as a run id and it is not valid. */
  invalid: boolean;
  /** True when no run was chosen in this browser and the app picked this one from the lab's list. */
  picked: boolean;
  /** A path on this app that keeps following this run: `?run=` is added whenever there is one. */
  withRun: (path: string) => string;
}

export function useRunRef(): RunRef {
  const [params] = useSearchParams();
  const { hash, state } = useLocation();
  const navigate = useNavigate();
  const { runId: contextId, followRun } = useRunContext();
  const fromAddress = params.get("run") || null;
  const given = fromAddress ?? contextId;
  const runId = given && RUN_ID.test(given) ? given : null;

  // A run the address names becomes the current run. Once per address: a run the lab no longer has is forgotten
  // (NoRunNotice's `gone`), and the address it is still in must not bring it straight back.
  const followed = useRef<string | null>(null);
  useEffect(() => {
    if (!fromAddress || runId !== fromAddress || followed.current === runId) return;
    followed.current = runId;
    followRun(runId);
  }, [fromAddress, runId, followRun]);

  // A run from the context goes into the address, first, beside what is there: a reload or a copied link keeps it.
  useEffect(() => {
    if (fromAddress || !runId) return;
    navigate({ search: searchWithRun(params, runId), hash }, { replace: true, state });
  }, [fromAddress, runId, params, hash, state, navigate]);

  return {
    runId,
    invalid: Boolean(given) && runId === null,
    picked: runId !== null && runId === fromAddress && isPicked(state),
    withRun: (path) => (runId ? `${path}?run=${encodeURIComponent(runId)}` : path),
  };
}

const STATE: Record<StepStatus, string> = {
  done: "Finished", running: "Running", failed: "Failed", pending: "Waiting", skipped: "Skipped",
};
const SHOWN = 10; // runs in the list; the lab may hold many more
const linkClass = "font-semibold text-[#08223b] underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]";

/** "finished 2026-11-12 09:21 UTC", or when it started for a run that has not finished. */
const whenOf = (run: RunManifest) =>
  run.finished_at ? `finished ${formatWhen(run.finished_at)}` : `started ${formatWhen(run.created_at)}`;

/** The lab's newest runs, newest first as the lab lists them, each with a link that opens it on `screen`. */
function RecentRuns({ runs, screen }: { runs: RunManifest[]; screen: RunScreen }) {
  if (runs.length === 0) return null;
  return (
    <div className="space-y-2">
      <ul aria-label="Recent runs" className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white px-4">
        {runs.slice(0, SHOWN).map((run) => (
          <li key={run.run_id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3 text-sm">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <code className="text-slate-900">{run.run_id}</code>
              <span className="font-medium text-slate-800">{STATE[run.status]}</span>
              <span className="text-slate-600">{whenOf(run)}</span>
            </div>
            <Link to={`${screen}?run=${encodeURIComponent(run.run_id)}`} aria-label={`Open run ${run.run_id}`} className={linkClass}>
              Open
            </Link>
          </li>
        ))}
      </ul>
      {runs.length > SHOWN && <p className="text-sm text-slate-600">Showing the newest {SHOWN} of {formatInt(runs.length)}.</p>}
    </div>
  );
}

/** The recent runs once the lab's list is in: a line while it loads, and why it did not load with a way to ask again. */
function RunList({ runs, screen }: { runs: Loaded<RunsList>; screen: RunScreen }) {
  if (runs.error) {
    return (
      <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600">
        <p>The list of runs did not load: {runs.error}.</p>
        <Button onClick={runs.reload}>Try again</Button>
      </div>
    );
  }
  if (!runs.data) return <p role="status" className="text-sm text-slate-600">Loading the recent runs…</p>;
  return <RecentRuns runs={runs.data.runs} screen={screen} />;
}

/** The one notice a screen shows when the app picked its run: which run it is, and a way to choose another. */
export function PickedNotice({ screen, runId }: { screen: RunScreen; runId: string }) {
  const runs = useLoad(() => api.runs(), "runs"); // for when the run finished, and for Choose another run
  const [choosing, setChoosing] = useState(false);
  const listId = useId();
  if (runs.loading) return null;
  const run = runs.data?.runs.find((r) => r.run_id === runId);
  return (
    <div className="space-y-3">
      <Notice kind="info" title={screen === "/run" ? "Showing the newest run" : "Showing the newest finished run"}>
        <p>No run was selected in this browser, so this is run <code>{runId}</code>{run ? `, ${whenOf(run)}` : ""}.</p>
        <div className="mt-3">
          <Button aria-expanded={choosing} aria-controls={listId} onClick={() => setChoosing((o) => !o)}>Choose another run</Button>
        </div>
      </Notice>
      {choosing && <div id={listId}><RunList runs={runs} screen={screen} /></div>}
    </div>
  );
}

// What each screen asks of a person when the lab has runs and none is chosen. Run always has one to take while the lab
// has any, so its sentence shows only if that rule changes.
const CHOOSE: Record<RunScreen, string> = {
  "/run": "Choose a recent run to follow, or start a new run.",
  "/results": "Choose a recent run to view its results, or start a new run.",
  "/review": "Choose a recent run to review its push, or start a new run.",
  "/timeline": "Choose a recent run to see its timeline, or start a new run.",
};

/** What a run screen shows when it has no run to follow: none chosen, an id that is refused (`invalid`), or a run the
 *  lab answered 404 for (`gone`). With none chosen, where the screen takes a run from the lab's list, it opens the newest
 *  that fits, replacing the address. Otherwise it lists the recent runs to choose from, beside Start a new run. */
export function NoRunNotice({ screen, invalid = false, gone = null }: {
  screen: RunScreen; invalid?: boolean; gone?: string | null;
}) {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { runId: current, setRunId } = useRunContext();
  const runs = useLoad(() => api.runs(), "runs");
  const pick = invalid || gone ? null : PICK[screen];
  const found = (pick && runs.data?.runs.find(pick)?.run_id) || null;
  useEffect(() => {
    if (found) navigate({ search: searchWithRun(params, found) }, { replace: true, state: pickedState });
  }, [found, params, navigate]);
  // A run the lab does not hold is not the current run any more, so the menu stops carrying it. The address keeps it,
  // and is waited for: a run from the context may not be in it yet, and forgetting it first would leave no run.
  const addressRun = params.get("run");
  useEffect(() => {
    if (gone && current === gone && addressRun === gone) setRunId(null);
  }, [gone, current, addressRun, setRunId]);

  const start = <div><Button onClick={() => navigate("/slice")}>Start a new run</Button></div>;
  // A refused id or a run the lab does not hold is said at once, whatever the list says, and nothing is picked instead.
  const problem = gone ? (
    <Notice kind="warning" title={`The lab has no run ${gone}`}>
      This lab does not hold that run. Its runs may have been cleared, or the link came from another lab. Choose a recent
      run, or start a new one.
    </Notice>
  ) : invalid ? (
    <Notice kind="warning" title="That is not a run id">
      The run id in the address is not one the lab makes. Choose a recent run, or start a new one.
    </Notice>
  ) : null;
  if (problem) {
    return (
      <div className="space-y-4">
        {problem}
        <RunList runs={runs} screen={screen} />
        {start}
      </div>
    );
  }
  if (runs.loading || found) return <p role="status" className="text-sm text-slate-600">Loading the recent runs…</p>;
  const list = runs.data?.runs ?? [];
  return (
    <div className="space-y-4">
      {runs.error ? (
        <Notice kind="warning" title="No run selected">
          <p>The list of runs did not load: {runs.error}.</p>
          <div className="mt-3"><Button onClick={runs.reload}>Try again</Button></div>
        </Notice>
      ) : list.length === 0
        ? <Notice kind="info" title="No runs yet">The lab has no runs yet. Pick a slice and start one.</Notice>
        : <Notice kind="info" title="No run selected">{CHOOSE[screen]}</Notice>}
      <RecentRuns runs={list} screen={screen} />
      {start}
    </div>
  );
}
