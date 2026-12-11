import { useEffect, useRef, useState, type ReactElement } from "react";
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api, isMock } from "./api/client";
import type { ConnectResult } from "./api/types";
import { RUN_SCREENS } from "./components/RunRef";
import { ShowCode } from "./components/ShowCode";
import { cx } from "./components/ui";
import Connect from "./screens/Connect";
import Enrichment from "./screens/Enrichment";
import Models from "./screens/Models";
import NextAction from "./screens/NextAction";
import Results from "./screens/Results";
import Review from "./screens/Review";
import Run from "./screens/Run";
import Slice from "./screens/Slice";
import Timeline from "./screens/Timeline";
import { useEnrichRunId } from "./state/enrichRun";
import { useNaRunId } from "./state/naRun";
import { RunProvider, useRunId } from "./state/run";

// All seven fraud/core screens remain routed and reachable.
export const SCREENS = [
  { path: "/connect", label: "Connect" },
  { path: "/slice", label: "Slice" },
  { path: "/models", label: "Models" },
  { path: "/run", label: "Run" },
  { path: "/results", label: "Results" },
  { path: "/review", label: "Review and push" },
  { path: "/timeline", label: "Timeline" },
] as const;

export const ENRICHMENT_SCREEN = { path: "/enrichment", label: "General enrichment" } as const;
export const NEXT_ACTION_SCREEN = { path: "/next-action", label: "Next action" } as const;

const FRAUD_LOOP = [
  { path: "/slice", label: "Slice" },
  { path: "/run", label: "Run & models" },
  { path: "/results", label: "Results" },
  { path: "/review", label: "Review and push" },
] as const;

const STEP_LOOP = [
  { step: "slice", label: "Slice" },
  { step: "run", label: "Run & models" },
  { step: "results", label: "Results" },
  { step: "review", label: "Review and push" },
] as const;

/** Whether the next action example is on: null while the probe is out, then true or false. */
function useNextActionOn(): boolean | null {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => {
    let live = true;
    api.naRuns().then(() => { if (live) setOn(true); }, () => { if (live) setOn(false); });
    return () => { live = false; };
  }, []);
  return on;
}

const BUILT: Record<string, ReactElement> = {
  "/connect": <Connect />,
  "/slice": <Slice />,
  "/models": <Models />,
  "/run": <Run />,
  "/results": <Results />,
  "/review": <Review />,
  "/timeline": <Timeline />,
};

function BrandMark() {
  return (
    <svg width="24" height="24" viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <g stroke="#08223B" strokeWidth="2.4" strokeLinecap="round">
        <line x1="9" y1="21.5" x2="22" y2="9" />
        <line x1="9" y1="21.5" x2="23.5" y2="24" />
        <line x1="22" y1="9" x2="23.5" y2="24" />
      </g>
      <circle cx="9" cy="21.5" r="4.8" fill="#08223B" />
      <circle cx="22" cy="9" r="4.2" fill="#E8A317" />
      <circle cx="23.5" cy="24" r="3.4" fill="#08223B" />
    </svg>
  );
}

function shortRun(id: string | null): string {
  if (!id) return "No run";
  return id.length > 14 ? `run-...${id.slice(-6)}` : id;
}

function ConnectionPopover({ mode, runId, naRunId, enrichRunId }: {
  mode: "enrichment" | "next" | "fraud"; runId: string | null; naRunId: string | null; enrichRunId: string | null;
}) {
  const [open, setOpen] = useState(false);
  const [conn, setConn] = useState<ConnectResult | null>(null);
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    api.connection().then((r) => { if (live) setConn(r); }, () => {});
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("mousedown", onDown); window.removeEventListener("keydown", onKey); };
  }, [open]);

  const activeRun = mode === "enrichment" ? enrichRunId : mode === "next" ? naRunId : runId;
  const hostLabel = conn?.edition === "enterprise" || conn?.query_uri?.includes("neo4j.io")
    ? "Aura"
    : conn?.ok ? "Neo4j" : "Disconnected";
  const withRun = (path: string) => (runId && RUN_SCREENS.includes(path) ? `${path}?run=${encodeURIComponent(runId)}` : path);

  return (
    <div ref={wrapRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-haspopup="dialog"
        className="inline-flex h-8 items-center gap-2 rounded-lg border border-[#e2e8f0] bg-[#f5f7fa] px-2.5 font-mono text-xs text-[#0b1826] transition-[border-color,background-color] duration-150 hover:border-[#cbd5e1] hover:bg-[#edf1f7] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]"
      >
        <span aria-hidden="true" className={cx("h-2 w-2 rounded-full", conn?.ok === false ? "bg-[#dc2626]" : "bg-[#059669]")} />
        <span>{shortRun(activeRun)} · {hostLabel}</span>
      </button>

      {open && (
        <div role="dialog" aria-label="Connection and workspace tools"
          className="absolute right-0 top-full z-50 mt-2 w-80 rounded-2xl border border-[#cbd5e1] bg-white p-4 shadow-xl">
          <div className="flex items-center justify-between gap-2">
            <strong className="font-display text-sm font-bold text-[#08223b]">
              {conn?.ok ? `Neo4j ${conn.neo4j_version ?? ""}` : "Graph connection"}
            </strong>
            <span className={cx(
              "rounded-full px-2.5 py-0.5 text-xs font-semibold",
              conn?.ok ? "bg-[#ecfdf5] text-[#059669]" : "bg-[#fef2f2] text-[#dc2626]",
            )}>
              {conn?.pull_route === "relate" ? "relate pull" : conn?.pull_route === "bolt" ? "Bolt fallback" : conn?.ok ? "Connected" : "Check link"}
            </span>
          </div>
          {conn?.query_uri && (
            <p className="mt-1.5 break-all font-mono text-xs text-[#526277]">{conn.query_uri}</p>
          )}
          {activeRun && (
            <p className="mt-2 text-xs text-[#526277]">
              Active run: <code className="font-mono text-[#08223b]">{activeRun}</code>
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-1.5 border-t border-[#e2e8f0] pt-3">
            <Link to="/connect" onClick={() => setOpen(false)}
              className="rounded-lg border border-[#e2e8f0] bg-[#f5f7fa] px-2.5 py-1.5 text-xs font-semibold text-[#08223b] hover:border-[#cbd5e1] hover:bg-[#edf1f7]">
              Connect
            </Link>
            <Link to="/models" onClick={() => setOpen(false)}
              className="rounded-lg border border-[#e2e8f0] bg-[#f5f7fa] px-2.5 py-1.5 text-xs font-semibold text-[#08223b] hover:border-[#cbd5e1] hover:bg-[#edf1f7]">
              Models &amp; factors
            </Link>
            <Link to={withRun("/timeline")} onClick={() => setOpen(false)}
              className="rounded-lg border border-[#e2e8f0] bg-[#f5f7fa] px-2.5 py-1.5 text-xs font-semibold text-[#08223b] hover:border-[#cbd5e1] hover:bg-[#edf1f7]">
              Timeline
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}

function HeaderBar({ nextAction }: { nextAction: boolean }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [runId] = useRunId();
  const naRunId = useNaRunId();
  const enrichRunId = useEnrichRunId();

  const isEnrich = location.pathname === ENRICHMENT_SCREEN.path;
  const isNext = location.pathname === NEXT_ACTION_SCREEN.path;
  const activeMode: "enrichment" | "next" | "fraud" = isEnrich ? "enrichment" : isNext ? "next" : "fraud";
  const activeStep = params.get("step") || "slice";

  const fraudTo = (path: string) =>
    runId && RUN_SCREENS.includes(path) ? `${path}?run=${encodeURIComponent(runId)}` : path;

  const stepTo = (basePath: string, storedRunId: string | null, step: string) => {
    const q = new URLSearchParams();
    if (storedRunId) q.set("run", storedRunId);
    q.set("step", step);
    const mock = params.get("mock");
    if (mock) q.set("mock", mock);
    const next = params.get("next");
    if (next) q.set("next", next);
    return `${basePath}?${q.toString()}`;
  };

  const switchGraph = (target: "enrichment" | "next" | "fraud") => {
    if (target === "enrichment") {
      navigate(stepTo(ENRICHMENT_SCREEN.path, enrichRunId, "slice"));
    } else if (target === "next") {
      navigate(stepTo(NEXT_ACTION_SCREEN.path, naRunId, "slice"));
    } else {
      navigate(fraudTo("/slice"));
    }
  };

  const homeTo = isEnrich
    ? stepTo(ENRICHMENT_SCREEN.path, enrichRunId, "slice")
    : isNext
      ? stepTo(NEXT_ACTION_SCREEN.path, naRunId, "slice")
      : "/slice";

  return (
    <header className="sticky top-0 z-40 border-b border-[#e2e8f0] bg-white/95 backdrop-blur-md">
      <div className="mx-auto flex min-h-[58px] max-w-[1380px] flex-wrap items-center gap-x-4 gap-y-2 px-5 sm:px-7">
        <Link to={homeTo}
          className="flex shrink-0 items-center gap-2.5 whitespace-nowrap font-display text-[18px] font-extrabold tracking-[-0.03em] text-[#08223b] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]">
          <BrandMark />
          <span>subgraph-lab</span>
        </Link>

        <div role="group" aria-label="Example graph"
          className="inline-flex shrink-0 rounded-full border border-[#e2e8f0] bg-[#f5f7fa] p-0.5">
          <button type="button" aria-pressed={isEnrich} onClick={() => switchGraph("enrichment")}
            className={cx(
              "rounded-full px-3 py-1 text-[13px] font-semibold whitespace-nowrap transition-[background-color,color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
              isEnrich ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]",
            )}>
            General enrichment
          </button>
          {nextAction && (
            <button type="button" aria-pressed={isNext} onClick={() => switchGraph("next")}
              className={cx(
                "rounded-full px-3 py-1 text-[13px] font-semibold whitespace-nowrap transition-[background-color,color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
                isNext ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]",
              )}>
              Next action
            </button>
          )}
          <button type="button" aria-pressed={activeMode === "fraud"} onClick={() => switchGraph("fraud")}
            className={cx(
              "rounded-full px-3 py-1 text-[13px] font-semibold whitespace-nowrap transition-[background-color,color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
              activeMode === "fraud" ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]",
            )}>
            Fraud detection
          </button>
        </div>

        <nav aria-label="Screens" className="flex flex-wrap items-center gap-1">
          {isEnrich || isNext ? (
            STEP_LOOP.map((item, i) => {
              const active = activeStep === item.step;
              const to = isEnrich
                ? stepTo(ENRICHMENT_SCREEN.path, enrichRunId, item.step)
                : stepTo(NEXT_ACTION_SCREEN.path, naRunId, item.step);
              return (
                <div key={item.step} className="inline-flex items-center">
                  {i > 0 && <span aria-hidden="true" className="px-1 text-xs text-[#cbd5e1] select-none">/</span>}
                  <Link
                    to={to}
                    aria-current={active ? "page" : undefined}
                    className={cx(
                      "relative inline-flex items-center gap-1.5 whitespace-nowrap px-2.5 py-4 text-[13px] font-semibold transition-[color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
                      active ? "text-[#08223b]" : "text-[#526277] hover:text-[#0b1826]",
                    )}
                  >
                    <span aria-hidden="true" className={cx("h-[7px] w-[7px] rounded-full", item.step === "review" ? "bg-[#e8a317]" : "bg-[#059669]")} />
                    {item.label}
                    {active && <span aria-hidden="true" className="absolute inset-x-2 bottom-0 h-[2.5px] rounded-t bg-[#e8a317]" />}
                  </Link>
                </div>
              );
            })
          ) : (
            FRAUD_LOOP.map((item, i) => (
              <div key={item.path} className="inline-flex items-center">
                {i > 0 && <span aria-hidden="true" className="px-1 text-xs text-[#cbd5e1] select-none">/</span>}
                <NavLink
                  to={fraudTo(item.path)}
                  className={({ isActive }) => cx(
                    "relative inline-flex items-center gap-1.5 whitespace-nowrap px-2.5 py-4 text-[13px] font-semibold transition-[color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
                    isActive ? "text-[#08223b]" : "text-[#526277] hover:text-[#0b1826]",
                  )}
                >
                  {({ isActive }) => (
                    <>
                      <span aria-hidden="true" className={cx("h-[7px] w-[7px] rounded-full", item.path === "/review" ? "bg-[#e8a317]" : "bg-[#059669]")} />
                      {item.label}
                      {isActive && <span aria-hidden="true" className="absolute inset-x-2 bottom-0 h-[2.5px] rounded-t bg-[#e8a317]" />}
                    </>
                  )}
                </NavLink>
              </div>
            ))
          )}
        </nav>

        <div className="ml-auto flex shrink-0 items-center gap-2.5 whitespace-nowrap">
          {isMock() && (
            <span className="rounded-full border border-[#f0d49a] bg-[#fdf6e7] px-2.5 py-0.5 text-xs font-semibold text-[#8a5b08]">
              Mock data
            </span>
          )}
          <ConnectionPopover mode={activeMode} runId={runId} naRunId={naRunId} enrichRunId={enrichRunId} />
          <ShowCode enrichment={isEnrich} />
        </div>
      </div>
    </header>
  );
}

export default function App() {
  const nextAction = useNextActionOn();
  return (
    <RunProvider>
      <div className="min-h-screen bg-white text-[#0b1826]">
        <HeaderBar nextAction={nextAction === true} />
        <main className="mx-auto max-w-[1320px] px-5 py-6 sm:px-7 sm:pb-12">
          <Routes>
            <Route path="/" element={<Navigate to="/enrichment?step=slice" replace />} />
            <Route path={ENRICHMENT_SCREEN.path} element={<Enrichment />} />
            {SCREENS.map((s) => (
              <Route key={s.path} path={s.path} element={BUILT[s.path]} />
            ))}
            {nextAction !== false && (
              <Route path={NEXT_ACTION_SCREEN.path}
                element={nextAction ? <NextAction /> : <p role="status" className="text-sm text-[#526277]">Loading...</p>} />
            )}
          </Routes>
        </main>
      </div>
    </RunProvider>
  );
}
