// A lab with several runs, for the tests of which run a screen shows. `GET /api/runs` in the mock still answers its one
// done run; a test that needs more spies on `api.runs` with these. Every time below is invented for the tests.
import { mockData, mockRunIds } from "../api/mock";
import type { RunManifest, RunsList, StepStatus } from "../api/types";

/** One entry of the lab's list: a manifest with its id, state and times. */
export function listed(run_id: string, status: StepStatus, created_at: string, finished_at: string | null = null): RunManifest {
  return { ...mockData.run, run_id, status, created_at, finished_at, steps: [] };
}

/** Newest first, as the lab lists them: a run still going, one that failed, then two that finished. Each id is one the
 *  mock answers for, so a screen that opens it has something to show. */
export const RECENT: RunsList = {
  runs: [
    listed(mockRunIds.advancing, "running", "2026-11-12T09:40:00Z"),
    listed(mockRunIds.failed, "failed", "2026-11-12T09:30:00Z", "2026-11-12T09:31:10Z"),
    listed(mockRunIds.fallback, "done", "2026-11-12T09:20:00Z", "2026-11-12T09:21:30Z"),
    listed(mockRunIds.done, "done", "2026-11-12T09:00:00Z", "2026-11-12T09:00:45Z"),
  ],
};

/** The newest run, and the newest finished one, in RECENT. */
export const NEWEST = mockRunIds.advancing;
export const NEWEST_DONE = mockRunIds.fallback;

/** A lab with no runs. */
export const NONE: RunsList = { runs: [] };
