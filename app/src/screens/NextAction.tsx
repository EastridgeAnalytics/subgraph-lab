// Next action: unified 4-step Eastridge Atlas workflow (Slice -> Run & models -> Results -> Review and push),
// matching the Fraud graph's structure while serving the help-desk conversation map, cluster tree, replays, and
// human-confirmed write-back to Neo4j.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type {
  NaConversationRow, NaMapTree, NaSliceEstimate, NaSliceHit, NaTreeNode,
  NextActionReview, NextActionRunSummary, PushEntity, PushResult, RunManifest, Step, StepStatus,
} from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { errorMessage, formatInt, formatMB } from "../components/format";
import { NaCheck } from "../components/NaCheck";
import { NaConversationView } from "../components/NaConversation";
import { NaMap, outcomeText } from "../components/NaMap";
import { NaTree } from "../components/NaTree";
import { ProgressBar, type ProgressTone } from "../components/Progress";
import { formatWhen } from "../components/score";
import { Button, Card, cx, Field, Notice, Page, Stat, Table, type Column } from "../components/ui";
import { useLoad, type Loaded } from "../components/useLoad";
import { setNaRunId } from "../state/naRun";
import { formatDuration } from "./Run";

const RUN_ID = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const POLL_MS = 1000;
const IN_PROGRESS: readonly StepStatus[] = ["pending", "running"];

const NA_LABELS = [
  "Conversation", "Turn", "Action", "Issue", "Customer", "Asset", "Product", "Firmware", "Article",
] as const;

const NA_EXAMPLE_CYPHER = `MATCH (c:Conversation)-[:HAS_TURN]->(t:Turn)-[:TOOK]->(a:Action)
OPTIONAL MATCH (c)-[:ABOUT_ASSET]->(d:Asset)-[:RUNS_FIRMWARE]->(f:Firmware)
RETURN c, t, a, d, f`;

type Counts = Record<string, number>;
const num = (c: Counts, k: string): number | null => (typeof c[k] === "number" ? c[k] : null);
const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${n === 1 ? one : many}`;
const humanize = (key: string) => { const w = key.replace(/_/g, " ").trim(); return w.charAt(0).toUpperCase() + w.slice(1); };

export const STEP_ORDER = ["pull", "frames", "embed", "map", "dataset", "train", "evaluate", "recommend", "stage", "review", "push"] as const;
const STEP_TEXT: Record<string, { title: string; line: (c: Counts) => string }> = {
  pull: {
    title: "Pull the conversations out of Neo4j",
    line: (c) => {
      const nodes = num(c, "nodes"), rels = num(c, "relationships");
      const parts = [nodes !== null && plural(nodes, "node"), rels !== null && plural(rels, "relationship")].filter((p): p is string => !!p);
      return `Copied the conversations, their turns, customers and devices into a Relate file for this run${parts.length ? `: ${parts.join(", ")}` : ""}.`;
    },
  },
  frames: {
    title: "Read each turn",
    line: () => "Turned the graph into tables: for each turn, the conversation so far and what the agent did next.",
  },
  embed: {
    title: "Learn a vector for each node",
    line: () => "Node2Vec walked the graph and gave every node a list of numbers that reflects what it is connected to.",
  },
  map: {
    title: "Map the conversations",
    line: (c) => {
      const clusters = num(c, "clusters"), tree = num(c, "tree_nodes");
      return `Gave each conversation one vector, grouped alike ones into ${clusters !== null ? plural(clusters, "cluster") : "clusters"}` +
        `${tree !== null ? ` (${plural(tree, "group")} with the smaller ones)` : ""}, and placed them on a flat map.`;
    },
  },
  dataset: {
    title: "Keep training apart",
    line: (c) => {
      const n = num(c, "conversations");
      return `Built the training graph from the ${n !== null ? plural(n, "training conversation") : "training conversations"} only, ` +
        "so the model never sees the ones it is tested on.";
    },
  },
  train: {
    title: "Learn the next action",
    line: (c) => {
      const n = num(c, "decision_points");
      return `Trained a graph neural network to pick the agent's next action${n !== null ? ` at ${plural(n, "turn")}` : ""}, ` +
        "and a simpler model without the graph to compare with.";
    },
  },
  evaluate: {
    title: "Replay the conversations it never saw",
    line: (c) => {
      const test = num(c, "test"), holdout = num(c, "holdout");
      const parts = [test !== null && `${formatInt(test)} test`, holdout !== null && `${formatInt(holdout)} held-out`].filter((p): p is string => !!p);
      const many = (test ?? 0) + (holdout ?? 0) === 1 ? "conversation" : "conversations";
      return `Played the model's choices forward in the simulator on ${parts.length ? `${parts.join(" and ")} ${many}` : "the test and held-out conversations"}.`;
    },
  },
  recommend: {
    title: "Rank the top three at each turn",
    line: (c) => {
      const n = num(c, "turns");
      return `Ranked the model's top three actions at ${n !== null ? `each of the ${plural(n, "turn")}` : "each turn"} in those conversations.`;
    },
  },
  stage: {
    title: "Stage the write-back",
    line: () => "Put everything to write back into the run's push file: the map, the tree, the replays and the recommendations.",
  },
  review: {
    title: "Dry run",
    line: (c) => {
      const n = num(c, "rows");
      return `Checked what the push would write against Neo4j, without writing anything${n !== null ? `: ${plural(n, "row")}` : ""}.`;
    },
  },
  push: {
    title: "Push to Neo4j",
    line: (c) => {
      const n = num(c, "rows");
      return `Wrote ${n !== null ? plural(n, "row") : "the run"} back to Neo4j after a person confirmed.`;
    },
  },
};

const PUSH_PENDING = "Waiting for a person to confirm on Review and push.";
const STATUS_LABEL: Record<StepStatus, string> = { pending: "Waiting", running: "Running", done: "Done", failed: "Failed", skipped: "Skipped" };
const DOT: Record<StepStatus, string> = {
  pending: "bg-slate-300", running: "bg-[#08223b]", done: "bg-[#059669]", failed: "bg-[#dc2626]", skipped: "bg-slate-400",
};
const BAR: Record<StepStatus, { value: number | null; tone: ProgressTone }> = {
  pending: { value: 0, tone: "slate" }, running: { value: null, tone: "indigo" }, done: { value: 1, tone: "green" },
  failed: { value: 1, tone: "red" }, skipped: { value: 0, tone: "slate" },
};

export function stepsOf(m: RunManifest): Step[] {
  const order = (name: string) => { const i = (STEP_ORDER as readonly string[]).indexOf(name); return i < 0 ? STEP_ORDER.length : i; };
  const asked = m.steps.filter((s) => !(m.status === "done" && s.status === "pending" && s.name !== "push"));
  return asked.map((s, i) => ({ s, i })).sort((a, b) => order(a.s.name) - order(b.s.name) || a.i - b.i).map(({ s }) => s);
}

function elapsed(step: Step): number | null {
  if (!step.started_at || !step.finished_at) return null;
  const ms = Date.parse(step.finished_at) - Date.parse(step.started_at);
  return Number.isNaN(ms) ? null : Math.max(0, ms);
}

function stepLine(s: Step, reviewed: boolean): { text: string; isNote: boolean } | null {
  if (s.status === "done") { const t = STEP_TEXT[s.name]; return t ? { text: t.line(s.counts), isNote: false } : null; }
  if (s.status === "failed" || s.status === "skipped") return s.note ? { text: s.note, isNote: true } : null;
  if (s.name === "push" && s.status === "pending" && reviewed) return { text: PUSH_PENDING, isNote: false };
  return null;
}

function Panel<T>({ state, what, empty, children }: {
  state: Loaded<T>; what: string; empty?: (data: T) => ReactNode | null; children: (data: T) => ReactNode;
}) {
  if (state.error) {
    return (
      <Notice kind="error" title={`${what} did not load`}>
        <p>{state.error}</p>
        <div className="mt-3"><Button size="sm" onClick={state.reload}>Try again</Button></div>
      </Notice>
    );
  }
  if (!state.data) return <p role="status" className="text-sm text-[#526277]">Loading {what.toLowerCase()}...</p>;
  const none = empty?.(state.data);
  if (none) return <>{none}</>;
  return <>{children(state.data)}</>;
}

type Gate = "ready" | "waiting" | "skipped" | "failed";
function stepGate(manifest: RunManifest | null, step: string): Gate {
  if (!manifest) return "waiting";
  const s = manifest.steps.find((x) => x.name === step);
  if (s?.status === "skipped") return "skipped";
  if (s?.status === "failed") return "failed";
  if (s?.status === "done" || manifest.status === "done") return "ready";
  return "waiting";
}

function GateText({ gate, what, children }: { gate: Gate; what: string; children: ReactNode }) {
  if (gate === "ready") return <>{children}</>;
  if (gate === "skipped") return <p className="text-sm text-[#526277]">This run skipped the step that makes {what}, so there is nothing to show.</p>;
  if (gate === "failed") return <p className="text-sm text-[#526277]">The step that makes {what} failed. See Run &amp; models.</p>;
  return <p role="status" className="text-sm text-[#526277]">Waiting for the step that makes {what}...</p>;
}

// ---- STEP 1: SLICE THE SUPPORT GRAPH ------------------------------------------------------------------------
type SliceMode = "schema" | "cypher" | "search";

function NextActionSlice({ hasRun, starting, onStart, onInspectRun }: {
  hasRun: boolean; starting: boolean; onStart: () => void; onInspectRun: () => void;
}) {
  const [mode, setMode] = useState<SliceMode>("schema");
  const [labels, setLabels] = useState<string[]>([...NA_LABELS]);
  const [family, setFamily] = useState("All families");
  const [outcome, setOutcome] = useState<"all" | "defeat" | "resolved">("all");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [query, setQuery] = useState(NA_EXAMPLE_CYPHER);
  const [text, setText] = useState("restarts on its own or escalated to a person");
  const [k, setK] = useState("50");
  const [hops, setHops] = useState("1");

  const [estimate, setEstimate] = useState<NaSliceEstimate | null>(null);
  const [estimating, setEstimating] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const toggleLabel = (lbl: string) => {
    setEstimate(null);
    setLabels((prev) => (prev.includes(lbl) ? (prev.length > 1 ? prev.filter((x) => x !== lbl) : prev) : [...prev, lbl]));
  };

  const doEstimate = async () => {
    setEstimating(true);
    setProblem(null);
    try {
      const res = await api.naSliceEstimate({
        mode,
        labels,
        family: family === "All families" ? null : family,
        outcome,
        since: since || null,
        until: until || null,
        query: mode === "cypher" ? query : null,
        text: mode === "search" ? text : null,
        k: mode === "search" ? (Number(k) || 50) : null,
        hops: mode === "search" ? (Number(hops) || 1) : null,
      });
      setEstimate(res);
    } catch (e) {
      setProblem(errorMessage(e));
    } finally {
      setEstimating(false);
    }
  };

  const hitColumns: Column<NaSliceHit>[] = useMemo(() => {
    const base: Column<NaSliceHit>[] = [
      { key: "conversation_id", header: "Conversation", render: (h) => <code className="font-mono font-semibold text-[#08223b]">{h.conversation_id}</code> },
      { key: "issue", header: "Customer issue", render: (h) => h.issue || "-" },
      { key: "device", header: "Device & firmware", render: (h) => <span className="text-[#526277]">{h.device || "-"}</span> },
      {
        key: "outcome", header: "Outcome",
        render: (h) => (
          <span className={cx(
            "inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold",
            h.outcome === "resolved" ? "bg-[#ecfdf5] text-[#059669]" : "bg-[#fef2f2] text-[#dc2626]",
          )}>
            {outcomeText(h.outcome)}
          </span>
        ),
      },
    ];
    if (estimate?.mode === "search") {
      base.push(
        { key: "rrf", header: "Fused score", align: "right", render: (h) => <span className="font-mono">{h.rrf != null ? h.rrf.toFixed(4) : "-"}</span> },
        {
          key: "found_by", header: "Found by",
          render: (h) => (
            <div className="flex flex-wrap gap-1.5">
              {(h.found_by ?? []).map((b) => (
                <span key={b} className={cx(
                  "rounded-full px-2.5 py-0.5 text-xs font-semibold",
                  b === "vector" ? "bg-[#e8eef6] text-[#08223b]" : "bg-[#fdf6e7] text-[#8a5b08]",
                )}>
                  {b === "vector" ? "Vector" : "Full text"}
                </span>
              ))}
            </div>
          ),
        },
      );
    }
    return base;
  }, [estimate?.mode]);

  const pctCap = estimate ? Number(((estimate.nodes / Math.max(1, estimate.cap)) * 100).toFixed(1)) : 0;

  return (
    <Page
      title="Slice the support graph"
      purpose="Pick which conversations and surrounding graph context to pull from Neo4j into Relate. Size the slice before anything moves."
      actions={hasRun ? <Button variant="primary" onClick={onInspectRun}>Inspect completed run &rarr;</Button> : undefined}
    >
      <section className="rounded-2xl border border-[#e2e8f0] bg-[#f5f7fa] p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <strong className="font-display text-base font-bold text-[#08223b]">
            {mode === "schema" ? "Select support subgraph by schema"
              : mode === "cypher" ? "Select support subgraph by Cypher"
              : "Search support conversations"}
          </strong>
          <div role="tablist" aria-label="Slice mode" className="inline-flex rounded-full border border-[#e2e8f0] bg-white p-0.5">
            {([["schema", "By schema"], ["cypher", "By Cypher"], ["search", "By search"]] as const).map(([id, label]) => (
              <button key={id} type="button" role="tab" aria-selected={mode === id}
                onClick={() => { setMode(id); setEstimate(null); setProblem(null); }}
                className={cx(
                  "rounded-full px-3.5 py-1.5 text-[13px] font-semibold transition-[background-color,color] duration-150",
                  mode === id ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]",
                )}>
                {label}
              </button>
            ))}
          </div>
        </div>

        {mode === "schema" && (
          <div className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Field as="select" label="Product family" value={family} onChange={(e) => { setFamily(e.target.value); setEstimate(null); }}>
                <option value="All families">All families</option>
                <option value="router">Router</option>
                <option value="camera">Camera</option>
                <option value="doorbell">Doorbell</option>
                <option value="hub">Hub</option>
                <option value="thermostat">Thermostat</option>
                <option value="plug">Plug</option>
              </Field>
              <Field as="select" label="Outcome filter" value={outcome} onChange={(e) => { setOutcome(e.target.value as "all" | "defeat" | "resolved"); setEstimate(null); }}>
                <option value="all">All outcomes (train + test)</option>
                <option value="defeat">Went badly (escalated)</option>
                <option value="resolved">Resolved only</option>
              </Field>
              <Field label="Since" type="date" value={since} onChange={(e) => { setSince(e.target.value); setEstimate(null); }} />
              <Field label="Until" type="date" value={until} onChange={(e) => { setUntil(e.target.value); setEstimate(null); }} />
            </div>

            <div>
              <p className="text-[13px] font-semibold text-[#08223b]">Node labels to pull into Relate</p>
              <div className="mt-2 flex flex-wrap gap-2">
                {NA_LABELS.map((lbl) => {
                  const on = labels.includes(lbl);
                  return (
                    <button key={lbl} type="button" aria-pressed={on} onClick={() => toggleLabel(lbl)}
                      className={cx(
                        "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[13px] font-semibold transition-[background-color,border-color] duration-150",
                        on ? "border-[#08223b] bg-[#e8eef6] text-[#08223b]" : "border-[#cbd5e1] bg-white text-[#526277] hover:border-[#94a3b8]",
                      )}>
                      <span aria-hidden="true">{on ? "✓" : "+"}</span>{lbl}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {mode === "cypher" && (
          <div className="mt-4 space-y-3">
            <Field as="textarea" label="Cypher query" rows={4} value={query} spellCheck={false}
              onChange={(e) => { setQuery(e.target.value); setEstimate(null); }} className="font-mono text-[13px]"
              hint="Runs in a strictly read-only transaction on the master graph." />
            <Button size="sm" onClick={() => { setQuery(NA_EXAMPLE_CYPHER); setEstimate(null); }} disabled={query === NA_EXAMPLE_CYPHER}>
              Use the example
            </Button>
          </div>
        )}

        {mode === "search" && (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap gap-2.5">
              <input type="text" aria-label="Search text" value={text}
                onChange={(e) => { setText(e.target.value); setEstimate(null); }}
                placeholder="restarts on its own or escalated to a person"
                className="h-11 min-w-[240px] flex-1 rounded-[11px] border-[1.5px] border-[#cbd5e1] bg-white px-4 text-[15px] text-[#0b1826] focus:border-[#08223b] focus:outline-none" />
              <Button variant="primary" busy={estimating} disabled={!text.trim() || starting} onClick={doEstimate} className="min-h-11 px-6">
                Estimate
              </Button>
              <Button busy={starting} disabled={!estimate || estimate.over_cap || estimating} onClick={onStart} className="min-h-11">
                Run this slice
              </Button>
            </div>
            <div className="flex flex-wrap items-center gap-4 text-[13px] text-[#526277]">
              <label className="inline-flex items-center gap-1.5">
                Hits (k):
                <input type="number" min={1} value={k} onChange={(e) => { setK(e.target.value); setEstimate(null); }}
                  className="w-16 rounded-md border border-[#cbd5e1] bg-white px-2 py-1 text-xs font-semibold text-[#0b1826]" />
              </label>
              <label className="inline-flex items-center gap-1.5">
                Hops:
                <input type="number" min={0} max={3} value={hops} onChange={(e) => { setHops(e.target.value); setEstimate(null); }}
                  className="w-14 rounded-md border border-[#cbd5e1] bg-white px-2 py-1 text-xs font-semibold text-[#0b1826]" />
              </label>
              <span>Slice cap: <strong className="text-[#0b1826]">200,000 nodes</strong></span>
            </div>
          </div>
        )}

        {mode !== "search" && (
          <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-[#e2e8f0] pt-4">
            <Button variant={estimate ? "secondary" : "primary"} busy={estimating} disabled={starting || (mode === "cypher" && !query.trim())} onClick={doEstimate}>
              Estimate
            </Button>
            <Button variant={estimate && !estimate.over_cap ? "primary" : "secondary"} busy={starting} disabled={!estimate || estimate.over_cap || estimating} onClick={onStart}>
              Run this slice
            </Button>
            <span className="text-[13px] text-[#526277]">
              {estimate ? (estimate.over_cap ? "Over the safety cap. Narrow the slice first." : "Slice verified under the safety cap.") : "Estimate first. Run unlocks once you see the size."}
            </span>
          </div>
        )}

        {problem && <div className="mt-4"><Notice kind="error" title="The estimate did not come back">{problem}</Notice></div>}
      </section>

      {estimate ? (
        <>
          {estimate.over_cap && (
            <Notice kind="warning" title="Over the cap">
              This slice is {formatInt(estimate.nodes)} nodes and the lab will not run one over {formatInt(estimate.cap)}. Narrow the slice, then estimate again.
            </Notice>
          )}
          <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
            <Stat label="Conversations matched" value={formatInt(estimate.conversations)} hint={`${labels.length} node labels selected`} />
            <Stat label="Total nodes in slice" value={formatInt(estimate.nodes)} meter={pctCap} hint={`${pctCap}% of ${formatInt(estimate.cap)} cap`} />
            <Stat label="Relationships" value={formatInt(estimate.relationships)} hint="Turns, actions, assets & firmware" />
            <Stat label="Estimated memory" value={formatMB(estimate.memory_bytes)} accent="emerald" hint="Fits cleanly in one Relate file" />
          </div>

          <Card
            title={estimate.mode === "search" ? "Top matching conversations" : "Sample conversations in this slice"}
            description={estimate.note ?? undefined}
            actions={hasRun ? <Button variant="primary" size="sm" onClick={onInspectRun}>Inspect completed run &rarr;</Button> : undefined}
          >
            <Table columns={hitColumns} rows={estimate.hits} rowKey={(h) => h.conversation_id} caption="Matched conversations"
              empty="No matching conversations found for this slice." />
          </Card>
        </>
      ) : (
        <div className="rounded-2xl border border-[#e2e8f0] bg-white px-6 py-10 text-center">
          <p className="font-semibold text-[#08223b]">Click Estimate to size the support subgraph before pulling from Neo4j.</p>
          <p className="mt-1.5 text-sm text-[#526277]">
            {hasRun
              ? "Or jump straight into the completed run via Run & models or Results above."
              : "Nothing is pulled until you review the size."}
          </p>
        </div>
      )}
    </Page>
  );
}

// ---- STEP 2: RUN & MODELS -----------------------------------------------------------------------------------
function Steps({ steps, finished }: { steps: Step[]; finished: boolean }) {
  const reviewed = steps.some((s) => s.name === "review" && s.status === "done");
  return (
    <ol aria-label="Steps" className="-my-3 divide-y divide-[#e2e8f0]">
      {steps.map((s) => {
        const title = STEP_TEXT[s.name]?.title ?? humanize(s.name);
        const label = s.status === "pending" && finished && !(s.name === "push" && reviewed) ? "Not run" : STATUS_LABEL[s.status];
        const bar = BAR[s.status];
        const took = elapsed(s);
        const counts = Object.entries(s.counts);
        const line = stepLine(s, reviewed);
        const note = s.note && !line?.isNote ? s.note : null;
        const featured = s.name === "map" || s.name === "train";
        return (
          <li key={s.name} data-step={s.name} className={cx("space-y-1.5 py-3.5", featured && "-mx-3 rounded-xl bg-[#fdf6e7]/70 px-3")}>
            <div className="grid grid-cols-1 items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,22rem)_minmax(0,1fr)_minmax(0,8rem)]">
              <div className="flex items-center gap-2">
                <span aria-hidden="true" className={cx("h-2.5 w-2.5 shrink-0 rounded-full", DOT[s.status])} />
                <span className="font-semibold text-[#08223b]">{title}</span>
              </div>
              <div className="flex items-center gap-3">
                <div className="flex-1"><ProgressBar label={title} value={bar.value} tone={bar.tone} valueText={label} /></div>
                <span className={cx("w-16 shrink-0 text-[13px] font-semibold", s.status === "failed" ? "text-[#dc2626]" : s.status === "done" ? "text-[#059669]" : "text-[#526277]")}>{label}</span>
              </div>
              <div className="text-[13px] tabular-nums text-[#526277] md:text-right">{took === null ? "" : formatDuration(took)}</div>
            </div>
            {line && <p className="pl-[1.125rem] text-sm text-[#526277]">{line.text}</p>}
            {(counts.length > 0 || note) && (
              <details className="pl-[1.125rem] text-xs text-[#526277]">
                <summary className="w-fit cursor-pointer rounded font-semibold text-[#08223b] hover:underline">Details</summary>
                <div className="mt-1.5 space-y-1">
                  {counts.length > 0 && (
                    <p className="flex flex-wrap gap-x-4 gap-y-1">
                      {counts.map(([k, v]) => <span key={k}>{humanize(k)} <strong className="text-[#08223b]">{formatInt(v)}</strong></span>)}
                    </p>
                  )}
                  {note && <p className="break-words">{note}</p>}
                </div>
              </details>
            )}
          </li>
        );
      })}
    </ol>
  );
}

// ---- STEP 3: ONE CONVERSATION -------------------------------------------------------------------------------
type Listed = NaConversationRow & { split: "test" | "holdout" };

export function defaultConversation(rows: Listed[]): Listed | null {
  return rows.find((r) => r.conversation_id === "CV-00567")
    ?? rows.find((r) => r.split === "holdout" && r.defeat && r.replay_defeat === false)
    ?? rows.find((r) => r.split === "holdout") ?? rows[0] ?? null;
}

function OneConversation({ runId, gate, selectedId, onSelectId, onOpen }: {
  runId: string; gate: Gate; selectedId: string | null; onSelectId: (id: string) => void; onOpen: (id: string | null) => void;
}) {
  const ready = gate === "ready";
  const list = useLoad<Listed[]>(ready ? async () => {
    const [test, holdout] = await Promise.all([api.naConversations(runId, "test"), api.naConversations(runId, "holdout")]);
    return [
      ...holdout.conversations.map((c): Listed => ({ ...c, split: "holdout" })),
      ...test.conversations.map((c): Listed => ({ ...c, split: "test" })),
    ];
  } : null, `na-conversations/${runId}/${ready}`);

  const [filter, setFilter] = useState("");
  const rows = list.data ?? [];
  const id = (selectedId !== null && rows.some((r) => r.conversation_id === selectedId) ? selectedId : null)
    ?? defaultConversation(rows)?.conversation_id ?? null;
  const detail = useLoad(id ? () => api.naConversation(runId, id) : null, `na-conversation/${runId}/${id}`);
  useEffect(() => { onOpen(id); }, [id, onOpen]);

  const q = filter.trim().toLowerCase();
  const filtered = rows.filter((r) => !q || r.conversation_id.toLowerCase().includes(q) || r.issue.toLowerCase().includes(q));
  // Show a concise set of quick highlight pills (defeat->resolved showcases first)
  const quickPills = useMemo(() => {
    const best = filtered.filter((r) => r.defeat && r.replay_defeat === false);
    const pool = best.length > 0 ? best : filtered;
    const pinned = id ? rows.find((r) => r.conversation_id === id) : null;
    const out = pinned ? [pinned, ...pool.filter((r) => r.conversation_id !== pinned.conversation_id)] : pool;
    return out.slice(0, 5);
  }, [filtered, rows, id]);

  return (
    <GateText gate={gate} what="the replays">
      <Panel state={list} what="The conversations"
        empty={(d) => (d.length === 0 ? <p className="text-sm text-[#526277]">This run has no test or held-out conversations.</p> : null)}>
        {(d) => (
          <div className="space-y-5">
            <div className="space-y-3 rounded-2xl border border-[#e2e8f0] bg-[#f5f7fa] p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <input
                  type="search"
                  aria-label="Filter conversations"
                  placeholder="Filter by ID or issue..."
                  value={filter}
                  onChange={(e) => {
                    const val = e.target.value;
                    setFilter(val);
                    const exact = d.find((r) => r.conversation_id.toLowerCase() === val.trim().toLowerCase());
                    if (exact) onSelectId(exact.conversation_id);
                  }}
                  className="h-9 w-64 rounded-[9px] border border-[#cbd5e1] bg-white px-3 text-sm text-[#0b1826] focus:border-[#08223b] focus:outline-none"
                />
                <div className="min-w-64 flex-1 sm:max-w-md">
                  <select aria-label="Conversation" value={id ?? ""} onChange={(e) => onSelectId(e.target.value)}
                    className="h-9 w-full rounded-[9px] border border-[#cbd5e1] bg-white px-2.5 text-xs font-medium text-[#0b1826]">
                    {filtered.map((r) => (
                      <option key={r.conversation_id} value={r.conversation_id}>
                        {r.conversation_id} · {r.issue} · {outcomeText(r.outcome)} · {r.split === "holdout" ? "held out" : "test"}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {quickPills.map((r) => (
                  <button key={r.conversation_id} type="button" onClick={() => onSelectId(r.conversation_id)}
                    className={cx(
                      "rounded-full border px-3 py-1 text-xs font-semibold transition-[background-color,border-color,color] duration-150",
                      r.conversation_id === id
                        ? "border-[#08223b] bg-[#08223b] text-white"
                        : "border-[#cbd5e1] bg-white text-[#0b1826] hover:border-[#08223b]",
                    )}>
                    <span className="font-mono">{r.conversation_id}</span> · {r.issue}
                  </button>
                ))}
              </div>
            </div>

            {detail.error ? (
              <Notice kind="error" title="The conversation did not load">
                <p>{detail.error}</p>
                <div className="mt-3"><Button size="sm" onClick={detail.reload}>Try again</Button></div>
              </Notice>
            ) : !detail.data
              ? <p role="status" className="text-sm text-[#526277]">Loading the conversation...</p>
              : <NaConversationView detail={detail.data} />}
          </div>
        )}
      </Panel>
    </GateText>
  );
}

// ---- STEP 4: REVIEW AND PUSH --------------------------------------------------------------------------------
const PLAN_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Entity", render: (e) => <code className="font-mono text-[13px] text-[#08223b]">{e.entity}</code> },
  { key: "kind", header: "Kind" },
  { key: "total", header: "Rows planned", align: "right", render: (e) => formatInt(e.total) },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
];
const RESULT_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Entity", render: (e) => <code className="font-mono text-[13px] text-[#08223b]">{e.entity}</code> },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
  { key: "landed", header: "Landed", render: (e) => (e.landed ? <span className="font-semibold text-[#059669]">Yes</span> : <span className="font-semibold text-[#dc2626]">No</span>) },
  { key: "error", header: "Error", render: (e) => e.error ?? "" },
];

export function pushSentence(plan: PushEntity[]): string {
  const sum = (kind: string) => plan.filter((e) => e.kind === kind).reduce((n, e) => n + e.total, 0);
  const created = plan.reduce((n, e) => n + e.created, 0), updated = plan.reduce((n, e) => n + e.updated, 0);
  return `This push writes ${plural(sum("node"), "node")} and ${plural(sum("relationship"), "relationship")} to the master graph ` +
    `(${formatInt(created)} new, ${formatInt(updated)} updated) and deletes nothing.`;
}

function ReviewAndPush({ runId, gate, onPushed, pushedAlready, tree, stage, conversationId }: {
  runId: string; gate: Gate; onPushed: (result: PushResult) => void; pushedAlready: boolean;
  tree: NaTreeNode[] | null; stage: Record<string, number> | null; conversationId: string | null;
}) {
  const ready = gate === "ready";
  const review = useLoad<NextActionReview>(ready ? () => api.naReview(runId) : null, `na-review/${runId}/${ready}`);
  const [asking, setAsking] = useState(false);
  const [pushing, setPushing] = useState(false);
  const inFlight = useRef(false);
  const [result, setResult] = useState<PushResult | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const confirmed = async () => {
    if (inFlight.current) return;
    inFlight.current = true; setPushing(true); setAsking(false); setFailed(null);
    try {
      const pushed = await api.naPush(runId, true);
      setResult(pushed);
      onPushed(pushed);
    } catch (e) {
      setFailed(errorMessage(e));
    } finally {
      inFlight.current = false; setPushing(false);
    }
  };

  return (
    <GateText gate={gate} what="the review">
      <Panel state={review} what="The review"
        empty={(d) => (d.plan.length === 0 ? <p className="text-sm text-[#526277]">The dry run lists nothing to send.</p> : null)}>
        {(d) => {
          const missing = Object.entries(d.missing_on_master).filter(([, n]) => n > 0);
          const sentence = pushSentence(d.plan);
          const nodes = d.plan.filter((e) => e.kind === "node"), rels = d.plan.filter((e) => e.kind !== "node");
          const nodeTotal = nodes.reduce((n, e) => n + e.total, 0);
          const relTotal = rels.reduce((n, e) => n + e.total, 0);
          const convMapped = d.plan.find((e) => e.entity === "Conversation")?.total ?? 0;

          return (
            <div className="space-y-6">
              {/* High-contrast Eastridge Navy Checkpoint Banner */}
              <section aria-label="What this push will do"
                className="flex flex-wrap items-center justify-between gap-5 rounded-2xl bg-[#08223b] px-6 py-6 text-white">
                <div className="max-w-2xl space-y-1.5">
                  <p className="font-display text-xl font-bold tracking-[-0.02em] text-white">{sentence}</p>
                  <p className="text-sm text-white/75">
                    Run <code className="font-mono text-[#ffd36a]">{d.run_id}</code> · Every write carries this run id so it can be retracted cleanly.
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-3">
                  {!result && (
                    <Button variant="gold" busy={pushing} disabled={missing.length > 0} onClick={() => setAsking(true)} className="min-h-11 px-5">
                      Push to the master graph
                    </Button>
                  )}
                  {result?.pushed && (
                    <span className="rounded-full bg-[#ecfdf5] px-3.5 py-1.5 text-sm font-semibold text-[#059669]">
                      ✓ Pushed to Neo4j
                    </span>
                  )}
                </div>
              </section>

              {d.push_requested_at && !result && (
                <Notice kind="info" title="An agent asked for this push">
                  It asked at {formatWhen(d.push_requested_at)}. Nothing has been sent. The push waits for you to confirm it here.
                </Notice>
              )}
              {missing.length > 0 && (
                <Notice kind="warning" title="Some nodes are not on the master graph">
                  <p>
                    The push links to nodes it does not create, and these are missing there:{" "}
                    {missing.map(([k, n]) => `${k} (${formatInt(n)})`).join(", ")}. It cannot start until they are on the master graph.
                  </p>
                </Notice>
              )}
              {pushing && <Notice kind="info">Sending to the master graph...</Notice>}
              {failed && (
                <Notice kind="error" title="The push request failed">
                  <p>{failed}</p>
                  <p className="mt-1">Nothing is deleted on the master graph. Pushing again sends only what did not land.</p>
                </Notice>
              )}
              {result && (
                <>
                  <Notice kind={result.pushed ? "success" : "error"}
                    title={result.pushed ? "Pushed to the master graph" : "The push stopped part way. Nothing was deleted."}>
                    <p>{result.message}</p>
                  </Notice>
                  <Card title="What landed">
                    <Table columns={RESULT_COLUMNS} rows={result.entities} rowKey={(e) => e.entity} caption="What landed" />
                  </Card>
                </>
              )}

              <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
                <Stat label="Nodes staged" value={formatInt(nodeTotal)} hint="Clusters, replays & run node" />
                <Stat label="Relationships staged" value={formatInt(relTotal)} hint="Tree links & top-3 picks" />
                <Stat label="Conversations mapped" value={formatInt(convMapped)} hint="Updated in place" />
                <Stat label="Deletions" value="0" accent="emerald" hint="Push never deletes" />
              </div>

              <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] lg:items-start">
                <Card title="Dry-run plan" description="What relate push --dry-run will write to Neo4j.">
                  <Table columns={PLAN_COLUMNS} rows={d.plan} rowKey={(e) => e.entity} caption="What the push would write" />
                  <details className="rounded-xl border border-[#e2e8f0]">
                    <summary className="cursor-pointer px-4 py-2.5 text-sm font-semibold text-[#08223b]">
                      The dry run, as Relate printed it
                    </summary>
                    <pre tabIndex={0} aria-label="Output of the dry run"
                      className="max-h-80 overflow-auto border-t border-[#e2e8f0] bg-[#0b1826] p-4 font-mono text-xs leading-relaxed text-slate-100">
                      {d.plan_text || "The dry run printed nothing."}
                    </pre>
                  </details>
                </Card>

                <NaCheck runId={runId} pushed={pushedAlready || Boolean(result?.pushed)} tree={tree} stage={stage} conversationId={conversationId} />
              </div>

              <ConfirmDialog open={asking} onCancel={() => setAsking(false)} onConfirm={confirmed}
                title="Push to the master graph?" confirmLabel="Confirm and push">
                <p className="font-semibold text-[#08223b]">{sentence}</p>
                <p className="text-[#526277]">Nodes: {nodes.map((e) => e.entity).join(", ")}.</p>
                <p className="text-[#526277]">Relationships: {rels.map((e) => e.entity).join("; ")}.</p>
                <ul className="list-disc space-y-1 pl-5 text-[#526277]">
                  <li><strong className="text-[#08223b]">Nothing is deleted</strong> on the master graph. A push never deletes.</li>
                  <li>Everything carries run id <code className="font-mono text-[#08223b]">{d.run_id}</code>. Pushing the same run twice changes nothing the second time.</li>
                </ul>
              </ConfirmDialog>
            </div>
          );
        }}
      </Panel>
    </GateText>
  );
}

// ---- MAIN SCREEN (Unified 4-step workflow) ------------------------------------------------------------------
export const PURPOSE = "Pull help-desk conversations from Neo4j into Relate, map them into clusters, replay held-out chats with a GNN, and confirm before writing back.";
export const READING_GUIDE: readonly (readonly [string, string])[] = [
  ["Slice", "choose which conversations and labels to pull and estimate the footprint first."],
  ["Run & models", "each step from pull to dry run, with Node2Vec, clustering and GNN replays."],
  ["Results", "the conversation map beside its clusters, and side-by-side conversation replays."],
  ["Review and push", "the dry-run diff and Neo4j Bloom checks before a person confirms."],
];

const pushedRows = (r: PushResult) => r.entities.reduce((n, e) => n + e.total, 0);
const STATE_TEXT: Record<StepStatus, string> = { pending: "waiting", running: "running", done: "finished", failed: "failed", skipped: "skipped" };
const runText = (r: NextActionRunSummary) =>
  `${r.run_id} · ${STATE_TEXT[r.status]} · ${r.finished_at ? `finished ${formatWhen(r.finished_at)}` : `started ${formatWhen(r.created_at)}`}`;

export default function NextAction() {
  const [params, setParams] = useSearchParams();
  const runs = useLoad(() => api.naRuns(), "na-runs");
  const reloadRuns = runs.reload;
  const fromAddress = params.get("run");
  const given = fromAddress && RUN_ID.test(fromAddress) ? fromAddress : null;
  const runId = given ?? runs.data?.runs[0]?.run_id ?? null;

  const rawStep = params.get("step");
  const step = (rawStep === "slice" || rawStep === "run" || rawStep === "results" || rawStep === "review") ? rawStep : "slice";
  const [resultTab, setResultTab] = useState<"map" | "replay">("map");
  const [pickCluster, setPickCluster] = useState<NaTreeNode | null>(null);
  const [chosenConv, setChosenConv] = useState<string | null>(null);

  const goStep = useCallback((nextStep: "slice" | "run" | "results" | "review") => {
    setParams((p) => { const n = new URLSearchParams(p); n.set("step", nextStep); return n; });
  }, [setParams]);

  const chooseRun = (id: string) => setParams((p) => { const n = new URLSearchParams(p); n.set("run", id); return n; });

  useEffect(() => {
    if (!runId) return;
    setNaRunId(runId);
    if (fromAddress !== runId) {
      setParams((p) => { const n = new URLSearchParams(p); n.set("run", runId); return n; }, { replace: true });
    }
  }, [runId, fromAddress, setParams]);

  const [seen, setSeen] = useState<{ id: string; manifest: RunManifest } | null>(null);
  const [problem, setProblem] = useState<{ id: string; text: string } | null>(null);
  const [round, setRound] = useState(0);
  useEffect(() => {
    if (!runId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const manifest = await api.naRun(runId);
        if (!live) return;
        setSeen({ id: runId, manifest }); setProblem(null);
        if (IN_PROGRESS.includes(manifest.status)) timer = setTimeout(poll, POLL_MS);
      } catch (e) {
        if (live) setProblem({ id: runId, text: errorMessage(e) });
      }
    };
    void poll();
    return () => { live = false; clearTimeout(timer); };
  }, [runId, round]);

  const [starting, setStarting] = useState(false);
  const [startProblem, setStartProblem] = useState<string | null>(null);
  const start = async () => {
    setStarting(true); setStartProblem(null);
    try {
      const { run_id } = await api.naStart();
      runs.reload();
      setParams((p) => { const n = new URLSearchParams(p); n.set("run", run_id); n.set("step", "run"); return n; });
      setRound((r) => r + 1);
    } catch (e) {
      setStartProblem(errorMessage(e));
    } finally {
      setStarting(false);
    }
  };

  const [pushResult, setPushResult] = useState<{ id: string; result: PushResult } | null>(null);
  const onPushed = useCallback((result: PushResult) => {
    if (runId) setPushResult({ id: runId, result });
    setRound((r) => r + 1);
    reloadRuns();
  }, [runId, reloadRuns]);

  const [openConversation, setOpenConversation] = useState<{ id: string; conversation: string | null } | null>(null);
  const onOpen = useCallback((conversation: string | null) => {
    if (runId) setOpenConversation({ id: runId, conversation });
  }, [runId]);

  const seenManifest = seen && runId && seen.id === runId ? seen.manifest : null;
  const listedFor = useRef<{ id: string; status: StepStatus } | null>(null);
  const seenStatus = seenManifest?.status ?? null;
  useEffect(() => {
    if (!runId || !seenStatus) return;
    const last = listedFor.current;
    listedFor.current = { id: runId, status: seenStatus };
    if (last && last.id === runId && last.status !== seenStatus) reloadRuns();
  }, [runId, seenStatus, reloadRuns]);

  const pushedHere = pushResult && pushResult.id === runId && pushResult.result.pushed ? pushResult.result : null;
  const manifest = useMemo(() => {
    if (!seenManifest || !pushedHere) return seenManifest;
    return {
      ...seenManifest,
      steps: seenManifest.steps.map((s): Step => (s.name === "push" && s.status !== "done"
        ? { ...s, status: "done", counts: { rows: pushedRows(pushedHere) }, note: null } : s)),
    };
  }, [seenManifest, pushedHere]);

  const error = problem && problem.id === runId ? problem.text : null;
  const list = runs.data?.runs ?? [];
  const gates = useMemo(() => ({
    map: stepGate(manifest, "map"), evaluate: stepGate(manifest, "evaluate"), review: stepGate(manifest, "review"),
  }), [manifest]);
  const steps = manifest ? stepsOf(manifest) : [];
  const treeReady = gates.map === "ready" && runId !== null;
  const points = useLoad(treeReady && step === "results" ? () => api.naMapPoints(runId!) : null, `na-points/${runId}/${treeReady}/${step === "results"}`);
  const tree = useLoad<NaMapTree>(treeReady ? () => api.naMapTree(runId!) : null, `na-tree/${runId}/${treeReady}`);
  const pushed = steps.some((s) => s.name === "push" && s.status === "done");
  const stage = manifest?.steps.find((s) => s.name === "stage" && s.status === "done")?.counts ?? null;
  const conversation = openConversation && openConversation.id === runId ? openConversation.conversation : null;

  // Step 1: Slice
  if (step === "slice") {
    return (
      <>
        {startProblem && <div className="mb-4"><Notice kind="error" title="The run did not start">{startProblem}</Notice></div>}
        <NextActionSlice hasRun={Boolean(runId)} starting={starting} onStart={start} onInspectRun={() => goStep("run")} />
      </>
    );
  }

  // Step 2: Run & models
  if (step === "run") {
    const mapCounts = manifest?.steps.find((s) => s.name === "map")?.counts ?? {};
    const trainCounts = manifest?.steps.find((s) => s.name === "train")?.counts ?? {};
    const evalCounts = manifest?.steps.find((s) => s.name === "evaluate")?.counts ?? {};
    const pullCounts = manifest?.steps.find((s) => s.name === "pull")?.counts ?? {};
    const replayedTotal = (num(evalCounts, "test") ?? 0) + (num(evalCounts, "holdout") ?? 0);

    return (
      <Page
        title="Run & models"
        purpose="Pulled the support conversations into one Relate file, learned Node2Vec vectors, built the cluster tree, and replayed unseen chats."
        actions={
          <>
            {manifest && <Button variant="primary" onClick={() => goStep("results")}>See the results &rarr;</Button>}
            {manifest && <Button onClick={() => goStep("review")}>Review and push</Button>}
          </>
        }
      >
        <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
          <div className="rounded-2xl border border-[#f0d49a] bg-[#fdf6e7] p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Node2Vec (PyG)</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {num(pullCounts, "nodes") !== null ? `${formatInt(num(pullCounts, "nodes")!)} nodes` : "Ready"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">Graph embeddings from turns, devices &amp; firmware</p>
          </div>
          <div className="rounded-2xl border border-[#f0d49a] bg-[#fdf6e7] p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Hierarchical Map</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {num(mapCounts, "clusters") !== null ? plural(num(mapCounts, "clusters")!, "cluster") : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">
              {num(mapCounts, "tree_nodes") !== null ? `${formatInt(num(mapCounts, "tree_nodes")!)} tree nodes, worst first` : "2D map & cluster tree"}
            </p>
          </div>
          <div className="rounded-2xl border border-[#e2e8f0] bg-white p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Next-Action GNN</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {num(trainCounts, "decision_points") !== null ? plural(num(trainCounts, "decision_points")!, "turn") : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">Trained strictly on train split</p>
          </div>
          <div className="rounded-2xl border border-[#e2e8f0] bg-white p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Simulator Replay</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {replayedTotal > 0 ? plural(replayedTotal, "chat") : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">Test &amp; held-out trajectories replayed</p>
          </div>
        </div>

        <Card title="The run">
          {runs.error ? (
            <Notice kind="error" title="The list of runs did not load">
              <p>{runs.error}</p>
              <div className="mt-3"><Button size="sm" onClick={runs.reload}>Try again</Button></div>
            </Notice>
          ) : runs.loading ? <p role="status" className="text-sm text-[#526277]">Loading the runs...</p>
            : list.length === 0 && !runId ? (
              <div className="space-y-3">
                <Notice kind="info" title="No runs yet">There are no next action runs yet. Start one from Slice or click below.</Notice>
                <Button variant="primary" busy={starting} onClick={start}>Start a run</Button>
              </div>
            ) : (
              <div className="flex flex-wrap items-end gap-3">
                <div className="min-w-64 flex-1">
                  <Field as="select" label="Run" value={runId ?? ""} onChange={(e) => chooseRun(e.target.value)}>
                    {runId && !list.some((r) => r.run_id === runId) && <option value={runId}>{runId}</option>}
                    {list.map((r) => <option key={r.run_id} value={r.run_id}>{runText(r)}</option>)}
                  </Field>
                </div>
                <Button busy={starting} onClick={start}>Start a new run</Button>
              </div>
            )}
          {startProblem && <Notice kind="error" title="The run did not start">{startProblem}</Notice>}
          {runId && error && (
            <Notice kind="error" title="The lab did not answer for this run">
              <p>{error}</p>
              <div className="mt-3"><Button size="sm" onClick={() => setRound((r) => r + 1)}>Try again</Button></div>
            </Notice>
          )}
          {runId && !manifest && !error && <p role="status" className="text-sm text-[#526277]">Loading run {runId}...</p>}
          {manifest && (
            <>
              <p role="status" className="text-sm text-[#526277]">
                Run <code className="font-mono text-[#08223b]">{manifest.run_id}</code>{" · "}
                {formatInt(steps.filter((s) => s.status === "done").length)} of {formatInt(steps.length)} steps done
              </p>
              <Steps steps={steps} finished={manifest.status === "done" || manifest.status === "failed"} />
            </>
          )}
        </Card>
      </Page>
    );
  }

  // Step 3: Results (Map & clusters | One conversation)
  if (step === "results") {
    return (
      <Page
        title={resultTab === "map" ? "Conversation map & clusters" : "One conversation replay"}
        purpose={resultTab === "map"
          ? "Each dot is a support conversation positioned by its graph vector. Pick a cluster to spotlight it, or click any dot to compare its path."
          : "Held-out and test conversations the model never trained on: logged agent turns beside the model's simulated path."}
        actions={
          <>
            <div role="tablist" aria-label="Next action results view" className="inline-flex rounded-full border border-[#e2e8f0] bg-[#f5f7fa] p-0.5">
              <button type="button" role="tab" aria-selected={resultTab === "map"} onClick={() => setResultTab("map")}
                className={cx("rounded-full px-3.5 py-1.5 text-[13px] font-semibold transition-[background-color,color] duration-150",
                  resultTab === "map" ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]")}>
                Map &amp; clusters
              </button>
              <button type="button" role="tab" aria-selected={resultTab === "replay"} onClick={() => setResultTab("replay")}
                className={cx("rounded-full px-3.5 py-1.5 text-[13px] font-semibold transition-[background-color,color] duration-150",
                  resultTab === "replay" ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]")}>
                One conversation
              </button>
            </div>
            <Button variant="primary" onClick={() => goStep("review")}>Review and push &rarr;</Button>
          </>
        }
      >
        {!runId ? (
          <Notice kind="info" title="No run selected">Start a run from Slice first to view the map and replays.</Notice>
        ) : resultTab === "map" ? (
          <GateText gate={gates.map} what="the map">
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.55fr)_minmax(340px,420px)] lg:items-start">
              <Panel state={points} what="The map"
                empty={(d) => (d.points.length === 0 ? <p className="text-sm text-[#526277]">This run mapped no conversations.</p> : null)}>
                {(d) => (
                  <NaMap
                    points={d.points}
                    selected={pickCluster}
                    onClear={() => setPickCluster(null)}
                    onOpenConversation={(cid) => { setChosenConv(cid); setResultTab("replay"); }}
                  />
                )}
              </Panel>

              <div className="space-y-2.5">
                <div className="flex items-baseline justify-between">
                  <h2 className="font-display text-[19px] font-bold tracking-[-0.02em] text-[#08223b]">The clusters</h2>
                  <span className="text-[13px] text-[#526277]">Worst rate first</span>
                </div>
                <Panel state={tree} what="The cluster tree"
                  empty={(d) => (d.nodes.length === 0 ? <p className="text-sm text-[#526277]">This run found no clusters.</p> : null)}>
                  {(d) => <NaTree nodes={d.nodes} selected={pickCluster?.cluster_key ?? null} onSelect={setPickCluster} />}
                </Panel>
              </div>
            </div>
          </GateText>
        ) : (
          <OneConversation
            key={`conv-${runId}`}
            runId={runId}
            gate={gates.evaluate}
            selectedId={chosenConv}
            onSelectId={setChosenConv}
            onOpen={onOpen}
          />
        )}
      </Page>
    );
  }

  // Step 4: Review and push
  return (
    <Page
      title="Review and push"
      purpose="Check the dry-run diff before writing the clusters, map, and replays back to Neo4j. Nothing is ever deleted."
    >
      {!runId ? (
        <Notice kind="info" title="No run selected">Start or pick a run first to review its write-back.</Notice>
      ) : (
        <ReviewAndPush
          key={`review-${runId}`}
          runId={runId}
          gate={gates.review}
          onPushed={onPushed}
          pushedAlready={pushed}
          tree={tree.data?.nodes ?? null}
          stage={stage}
          conversationId={conversation}
        />
      )}
    </Page>
  );
}
