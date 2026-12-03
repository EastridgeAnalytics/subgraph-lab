// Which run a screen is about, for the four screens that follow one run: Run, Results, Review and push, Timeline.
// One rule (decision 55): `?run=` in the address, then the run this browser last used (the run context), then the
// lab's list, where Results and Timeline take the newest finished run and Run the newest run of any state. Review and
// push never takes one from the list: a push is only ever on a run a person chose. Whichever run is on screen becomes
// the current run, and the address always names it. The id goes into API paths, so one that is not a plain id is refused.
import { useEffect, useRef } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { RunManifest } from "../api/types";
import { useRunContext } from "../state/run";
import { Notice } from "./ui";
import { useLoad } from "./useLoad";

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

export interface RunRef {
  /** The run to show, or null when there is none or the id is not valid. */
  runId: string | null;
  /** True when something was given as a run id and it is not valid. */
  invalid: boolean;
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
    const next = new URLSearchParams([["run", runId], ...[...params].filter(([k]) => k !== "run")]);
    navigate({ search: `?${next.toString()}`, hash }, { replace: true, state });
  }, [fromAddress, runId, params, hash, state, navigate]);

  return {
    runId,
    invalid: Boolean(given) && runId === null,
    withRun: (path) => (runId ? `${path}?run=${encodeURIComponent(runId)}` : path),
  };
}

/** What a run screen shows when it has no run to follow. Where the screen takes a run from the lab's list, it asks for
 *  the list and opens the newest that fits, replacing the address; otherwise it shows a way to get one. */
export function NoRunNotice({ screen, invalid }: { screen: RunScreen; invalid: boolean }) {
  const navigate = useNavigate();
  const pick = invalid ? null : PICK[screen];
  const runs = useLoad(pick ? () => api.runs() : null, "runs");
  const found = (pick && runs.data?.runs.find(pick)?.run_id) || null;
  useEffect(() => {
    if (found) navigate({ search: `?run=${encodeURIComponent(found)}` }, { replace: true });
  }, [found, navigate]);

  if (runs.loading || found) return <p role="status" className="text-sm text-slate-600">Loading the recent runs…</p>;
  const link = (
    <Link to="/slice" className="font-medium text-indigo-700 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
      Slice
    </Link>
  );
  return invalid
    ? <Notice kind="warning" title="That is not a run id">The run id in the address is not one the lab makes. Start a run from {link}.</Notice>
    : <Notice kind="info" title="No run yet">There is nothing to show until a run starts. Pick a slice and start one from {link}.</Notice>;
}
