// Run & models (page 06): live step progress with model spotlight cards and top-level actions.
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { Fallback, Route, RunManifest, Step, StepStatus } from "../api/types";
import { errorMessage, errorStatus, formatInt } from "../components/format";
import { ProgressBar, type ProgressTone } from "../components/Progress";
import { NoRunNotice, PickedNotice, useRunRef } from "../components/RunRef";
import { Button, Card, cx, Notice, Page } from "../components/ui";

export const STEP_ORDER = [
  "pull", "indexes", "first_pass", "slice", "models", "score", "communities", "summaries", "stage", "review", "push",
] as const;

export const STEP_TITLES: Record<string, string> = {
  pull: "Pull the slice from the master graph",
  indexes: "Build the search indexes",
  first_pass: "First pass: embeddings and summaries",
  slice: "Pick the slice",
  models: "Run the models",
  score: "Score the accounts",
  communities: "Find the communities",
  summaries: "Write the community summaries",
  stage: "Stage the results in the push store",
  review: "Prepare the review: dry run and delta",
  push: "Push to the master graph",
};

const POLL_MS = 1000;
const IN_PROGRESS: readonly StepStatus[] = ["pending", "running"];
const ROUTE_NAMES: Record<Route, string> = { relate: "Relate", bolt: "Bolt" };

const humanize = (key: string) => {
  const words = key.replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
};
export const stepTitle = (name: string) => STEP_TITLES[name] ?? humanize(name);

export function formatDuration(ms: number): string {
  if (ms < 100) return "under 0.1 s";
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)} s`;
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} min ${String(s % 60).padStart(2, "0")} s`;
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`;
}

function elapsedMs(step: Step, now: number): number | null {
  if (!step.started_at) return null;
  const start = Date.parse(step.started_at);
  const end = step.finished_at ? Date.parse(step.finished_at) : step.status === "running" ? now : NaN;
  return Number.isNaN(start) || Number.isNaN(end) ? null : Math.max(0, end - start);
}

const STATUS_LABEL: Record<StepStatus, string> = {
  pending: "Waiting", running: "Running", done: "Done", failed: "Failed", skipped: "Skipped",
};
const DOT: Record<StepStatus, string> = {
  pending: "bg-slate-300", running: "bg-[#08223b]", done: "bg-[#059669]", failed: "bg-[#dc2626]", skipped: "bg-slate-400",
};
const BAR: Record<StepStatus, { value: number | null; tone: ProgressTone }> = {
  pending: { value: 0, tone: "slate" }, running: { value: null, tone: "indigo" }, done: { value: 1, tone: "green" },
  failed: { value: 1, tone: "red" }, skipped: { value: 0, tone: "slate" },
};

function stepsOf(m: RunManifest): Step[] {
  const known: Step[] = STEP_ORDER.map((name) => m.steps.find((s) => s.name === name) ?? { name, status: "pending", counts: {} });
  const extra = m.steps.filter((s) => !(STEP_ORDER as readonly string[]).includes(s.name));
  return [...known, ...extra];
}

function StepRow({ step, run, fallback, now, resume }: {
  step: Step; run: RunManifest; fallback: Fallback | undefined; now: number; resume: ReactNode;
}) {
  const finished = run.status === "done" || run.status === "failed";
  const label = step.status === "pending" && finished ? "Not run" : STATUS_LABEL[step.status];
  const title = stepTitle(step.name);
  const bar = BAR[step.status];
  const took = elapsedMs(step, now);
  const counts = Object.entries(step.counts);
  const route = run.routes[step.name];
  const failed = step.status === "failed";
  const featured = step.name === "models";

  return (
    <li className={cx("space-y-2 py-3.5", featured && "-mx-3 rounded-xl bg-[#fdf6e7] px-3")}>
      <div className="grid grid-cols-1 items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,20rem)_minmax(0,1fr)_minmax(0,8rem)]">
        <div className="flex items-center gap-2">
          <span aria-hidden="true" className={cx("h-2.5 w-2.5 shrink-0 rounded-full", DOT[step.status])} />
          <span className="font-semibold text-[#08223b]">{title}</span>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex-1"><ProgressBar label={title} value={bar.value} tone={bar.tone} valueText={label} /></div>
          <span className={cx("w-16 shrink-0 text-[13px] font-semibold",
            failed ? "text-[#dc2626]" : step.status === "done" ? "text-[#059669]" : "text-[#526277]")}>{label}</span>
        </div>
        <div className="text-[13px] tabular-nums text-[#526277] md:text-right">{took === null ? "" : formatDuration(took)}</div>
      </div>

      {(counts.length > 0 || route) && (
        <p className="flex flex-wrap gap-x-4 gap-y-1 pl-[1.125rem] text-[13px] text-[#526277]">
          {counts.map(([k, v]) => (
            <span key={k}>{humanize(k)} <strong className="text-[#08223b]">{formatInt(v)}</strong></span>
          ))}
          {route && <span>Route <strong className="text-[#08223b]">{ROUTE_NAMES[route]}{fallback?.route === route ? " (fallback)" : ""}</strong></span>}
        </p>
      )}
      {step.status === "pending" && step.name === "push" && (
        <p className="pl-[1.125rem] text-[13px] text-[#526277]">Nothing is sent until you confirm on Review and push.</p>
      )}
      {!failed && step.note && <p className="pl-[1.125rem] text-xs text-[#526277]">{step.note}</p>}
      {failed && (
        <div className="pl-[1.125rem]">
          <Notice kind="error" title={`${title} failed`}>
            <p>{step.note || "The lab did not say why."}</p>
            {resume && <div className="mt-3">{resume}</div>}
          </Notice>
        </div>
      )}
    </li>
  );
}

export default function Run() {
  const navigate = useNavigate();
  const { runId, invalid, picked, withRun } = useRunRef();

  const [seen, setSeen] = useState<{ id: string; manifest: RunManifest } | null>(null);
  const [problem, setProblem] = useState<{ id: string; text: string; status: number | null } | null>(null);
  const [round, setRound] = useState(0);
  const [resuming, setResuming] = useState(false);
  const resumeBusy = useRef(false);
  const [resumeProblem, setResumeProblem] = useState<string | null>(null);

  useEffect(() => {
    if (!runId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const manifest = await api.run(runId);
        if (!live) return;
        setSeen({ id: runId, manifest });
        setProblem(null);
        if (IN_PROGRESS.includes(manifest.status)) timer = setTimeout(poll, POLL_MS);
      } catch (e) {
        if (live) setProblem({ id: runId, text: errorMessage(e), status: errorStatus(e) });
      }
    };
    void poll();
    return () => { live = false; clearTimeout(timer); };
  }, [runId, round]);

  const onResume = async () => {
    if (!runId || resumeBusy.current) return;
    resumeBusy.current = true; setResuming(true); setResumeProblem(null);
    try {
      await api.resume(runId);
      setRound((r) => r + 1);
    } catch (e) {
      setResumeProblem(errorMessage(e));
    } finally {
      resumeBusy.current = false; setResuming(false);
    }
  };

  const purpose = "One bar per step, with live counts. A step that fails says what failed and offers to resume.";
  if (!runId) return <Page title="Run" purpose={purpose}><NoRunNotice screen="/run" invalid={invalid} /></Page>;
  if (problem?.id === runId && problem.status === 404) {
    return <Page title="Run" purpose={purpose}><NoRunNotice screen="/run" gone={runId} /></Page>;
  }

  const manifest = seen && seen.id === runId ? seen.manifest : null;
  const error = problem && problem.id === runId ? problem.text : null;
  const steps = manifest ? stepsOf(manifest) : [];
  const doneCount = steps.filter((s) => s.status === "done").length;
  const now = Date.now();

  const resumeFor = (step: Step) => step.name === "push"
    ? <Button onClick={() => navigate(withRun("/review"))}>Open Review and push</Button>
    : <Button variant="primary" busy={resuming} onClick={onResume}>Resume</Button>;
  const failedStep = steps.find((s) => s.status === "failed");

  const modelCounts = manifest?.steps.find((s) => s.name === "models")?.counts ?? {};
  const scoreCounts = manifest?.steps.find((s) => s.name === "score")?.counts ?? {};
  const commCounts = manifest?.steps.find((s) => s.name === "communities")?.counts ?? {};
  const tgn = modelCounts.tgn_accounts;
  const lpformer = modelCounts.lpformer_accounts;
  const communitiesN = commCounts.communities ?? scoreCounts.communities;
  const alertsN = scoreCounts.alerts;
  const accountsN = scoreCounts.accounts;

  return (
    <Page
      title="Run"
      purpose={purpose}
      actions={manifest ? (
        <>
          <Button size="sm" onClick={() => navigate("/models")}>Configure models</Button>
          {manifest.status === "done" && (
            <>
              <Button variant="primary" onClick={() => navigate(withRun("/results"))}>See the results</Button>
              <Button onClick={() => navigate(withRun("/review"))}>Review and push</Button>
            </>
          )}
        </>
      ) : undefined}
    >
      {picked && <PickedNotice screen="/run" runId={runId} />}
      {error && (
        <Notice kind="error" title="The lab did not answer for this run">
          <p>{error}</p>
          <div className="mt-3"><Button size="sm" onClick={() => setRound((r) => r + 1)}>Try again</Button></div>
        </Notice>
      )}
      {!manifest && !error && <p role="status" className="text-sm text-[#526277]">Loading run {runId}...</p>}

      {manifest && (
        <>
          <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
            <div className="rounded-2xl border border-[#f0d49a] bg-[#fdf6e7] p-4">
              <p className="font-display text-[15px] font-bold text-[#08223b]">TGN (PyG)</p>
              <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
                {typeof tgn === "number" ? `${formatInt(tgn)} accounts` : "—"}
              </p>
              <p className="mt-0.5 text-xs text-[#526277]">Temporal graph network on timed payments</p>
            </div>
            <div className="rounded-2xl border border-[#f0d49a] bg-[#fdf6e7] p-4">
              <p className="font-display text-[15px] font-bold text-[#08223b]">LPFormer (PyG)</p>
              <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
                {typeof lpformer === "number" ? `${formatInt(lpformer)} accounts` : "—"}
              </p>
              <p className="mt-0.5 text-xs text-[#526277]">Link prediction across 2-hop payment paths</p>
            </div>
            <div className="rounded-2xl border border-[#e2e8f0] bg-white p-4">
              <p className="font-display text-[15px] font-bold text-[#08223b]">Communities</p>
              <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
                {typeof communitiesN === "number" ? `${formatInt(communitiesN)} rings` : "—"}
              </p>
              <p className="mt-0.5 text-xs text-[#526277]">Seeded Louvain &amp; shared identifiers</p>
            </div>
            <div className="rounded-2xl border border-[#e2e8f0] bg-white p-4">
              <p className="font-display text-[15px] font-bold text-[#08223b]">Alerts</p>
              <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
                {typeof alertsN === "number" ? `${formatInt(alertsN)} alerts` : "—"}
              </p>
              <p className="mt-0.5 text-xs text-[#526277]">
                {typeof accountsN === "number" ? `${formatInt(accountsN)} accounts scored` : "Noisy-or risk policy"}
              </p>
            </div>
          </div>

          <p role="status" className="text-sm text-[#526277]">
            Run <code className="font-mono text-[#08223b]">{manifest.run_id}</code>{" · "}
            {formatInt(doneCount)} of {formatInt(steps.length)} steps done{" · "}
            <strong className="text-[#08223b]">{STATUS_LABEL[manifest.status]}</strong>
          </p>

          {manifest.fallbacks.map((f, i) => (
            <Notice key={`${f.step}-${f.at}-${i}`} kind="warning" title={`${stepTitle(f.step)}: took the ${ROUTE_NAMES[f.route]} fallback route`}>
              {f.reason}
            </Notice>
          ))}

          {manifest.status === "failed" && !failedStep && (
            <Notice kind="error" title="The run failed">
              <p>The lab did not name the step that failed.</p>
              <div className="mt-3"><Button variant="primary" busy={resuming} onClick={onResume}>Resume</Button></div>
            </Notice>
          )}
          {resumeProblem && <Notice kind="error" title="The run did not resume">{resumeProblem}</Notice>}

          <Card title="Steps">
            <ol aria-label="Steps" className="-my-3 divide-y divide-[#e2e8f0]">
              {steps.map((s) => (
                <StepRow key={s.name} step={s} run={manifest} now={now}
                  fallback={manifest.fallbacks.find((f) => f.step === s.name)}
                  resume={s === failedStep ? resumeFor(s) : null} />
              ))}
            </ol>
          </Card>
        </>
      )}
    </Page>
  );
}
