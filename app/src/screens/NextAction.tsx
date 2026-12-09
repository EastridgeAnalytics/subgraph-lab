// Next action: one screen that shows how the lab works on the help-desk example and what it adds. It maps the
// conversations, shows the clusters, sets one conversation's logged path beside the model's replay, and writes all of it
// back to the master graph only after a person confirms. It uses the server's routes under /api/next-action, and only
// exists in the app while the example is switched on (App.tsx asks GET /api/next-action/runs).
// It shows no accuracy numbers and makes no claim that the model is better: it shows what happened in each conversation.
// It opens with what it is and how to read it, and ends with how to check the run in Neo4j (NaCheck), in the words of
// demo/next-action/README.md. "Went badly" is the screen's word for a defeat; the code and the data keep `defeat`.
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type {
  NaConversationRow, NaMapTree, NaTreeNode, NextActionReview, NextActionRunSummary, PushEntity, PushResult, RunManifest, Step,
  StepStatus,
} from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { errorMessage, formatInt } from "../components/format";
import { NaCheck } from "../components/NaCheck";
import { NaConversationView } from "../components/NaConversation";
import { NaMap, outcomeText } from "../components/NaMap";
import { NaTree } from "../components/NaTree";
import { ProgressBar, type ProgressTone } from "../components/Progress";
import { formatWhen } from "../components/score";
import { Button, Card, cx, Field, Notice, Page, Table, type Column } from "../components/ui";
import { useLoad, type Loaded } from "../components/useLoad";
import { setNaRunId } from "../state/naRun";
import { formatDuration } from "./Run";

const RUN_ID = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const POLL_MS = 1000;
const IN_PROGRESS: readonly StepStatus[] = ["pending", "running"];

// The steps in the order they run (the server's NEXT_ACTION_STEP_ORDER). Each has a plain title and one plain line built
// from its counts; a clause whose count is missing is left out. The raw counts and the note sit under the step's Details.
type Counts = Record<string, number>;
const num = (c: Counts, k: string): number | null => (typeof c[k] === "number" ? c[k] : null);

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
const PUSH_PENDING = "Waiting for a person to confirm, below.";
const STATUS_LABEL: Record<StepStatus, string> = { pending: "Waiting", running: "Running", done: "Done", failed: "Failed", skipped: "Skipped" };
const DOT: Record<StepStatus, string> = {
  pending: "bg-slate-300", running: "bg-indigo-600", done: "bg-emerald-600", failed: "bg-red-600", skipped: "bg-slate-400",
};
const BAR: Record<StepStatus, { value: number | null; tone: ProgressTone }> = {
  pending: { value: 0, tone: "slate" }, running: { value: null, tone: "indigo" }, done: { value: 1, tone: "green" },
  failed: { value: 1, tone: "red" }, skipped: { value: 0, tone: "slate" },
};
const humanize = (key: string) => { const w = key.replace(/_/g, " ").trim(); return w.charAt(0).toUpperCase() + w.slice(1); };
const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${n === 1 ? one : many}`;

/** The steps to show, in the order they run (any the server adds later go last). A step the run's spec did not ask for
 *  is still pending when the run is done, and is not shown; the push is always shown, since it waits for a person. */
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

/** The plain line under a step's title: what it did, from its counts, once it is done. A failed or skipped step says why
 *  (its note); the push, while it waits after the dry run, says it waits for a person. */
function stepLine(s: Step, reviewed: boolean): { text: string; isNote: boolean } | null {
  if (s.status === "done") { const t = STEP_TEXT[s.name]; return t ? { text: t.line(s.counts), isNote: false } : null; }
  if (s.status === "failed" || s.status === "skipped") return s.note ? { text: s.note, isNote: true } : null;
  if (s.name === "push" && s.status === "pending" && reviewed) return { text: PUSH_PENDING, isNote: false };
  return null;
}

function Steps({ steps, finished }: { steps: Step[]; finished: boolean }) {
  const reviewed = steps.some((s) => s.name === "review" && s.status === "done");
  return (
    <ol aria-label="Steps" className="-my-3 divide-y divide-slate-100">
      {steps.map((s) => {
        const title = STEP_TEXT[s.name]?.title ?? humanize(s.name);
        const label = s.status === "pending" && finished && !(s.name === "push" && reviewed) ? "Not run" : STATUS_LABEL[s.status];
        const bar = BAR[s.status];
        const took = elapsed(s);
        const counts = Object.entries(s.counts);
        const line = stepLine(s, reviewed);
        const note = s.note && !line?.isNote ? s.note : null; // a note already shown as the line is not repeated below
        return (
          <li key={s.name} data-step={s.name} className="space-y-1.5 py-3">
            <div className="grid grid-cols-1 items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,22rem)_minmax(0,1fr)_minmax(0,8rem)]">
              <div className="flex items-center gap-2">
                <span aria-hidden="true" className={cx("h-2.5 w-2.5 shrink-0 rounded-full", DOT[s.status])} />
                <span className="font-medium text-slate-900">{title}</span>
              </div>
              <div className="flex items-center gap-3">
                <div className="flex-1"><ProgressBar label={title} value={bar.value} tone={bar.tone} valueText={label} /></div>
                <span className={cx("w-16 shrink-0 text-sm", s.status === "failed" ? "font-medium text-red-800" : "text-slate-600")}>{label}</span>
              </div>
              <div className="text-sm text-slate-600 md:text-right">{took === null ? "" : formatDuration(took)}</div>
            </div>
            {line && <p className="pl-[1.125rem] text-sm text-slate-700">{line.text}</p>}
            {(counts.length > 0 || note) && (
              <details className="pl-[1.125rem] text-sm text-slate-600">
                <summary className="w-fit cursor-pointer rounded font-medium text-slate-700 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
                  Details
                </summary>
                <div className="mt-1.5 space-y-1">
                  {counts.length > 0 && (
                    <p className="flex flex-wrap gap-x-4 gap-y-1">
                      {counts.map(([k, v]) => <span key={k}>{humanize(k)} <span className="font-medium text-slate-900">{formatInt(v)}</span></span>)}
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

/** One panel's loading, error and empty states, in the style of the other screens. */
function Panel<T>({ state, what, empty, children }: {
  state: Loaded<T>; what: string; empty?: (data: T) => ReactNode | null; children: (data: T) => ReactNode;
}) {
  if (state.error) {
    return (
      <Notice kind="error" title={`${what} did not load`}>
        <p>{state.error}</p>
        <div className="mt-3"><Button onClick={state.reload}>Try again</Button></div>
      </Notice>
    );
  }
  if (!state.data) return <p role="status" className="text-sm text-slate-600">Loading {what.toLowerCase()}…</p>;
  const none = empty?.(state.data);
  if (none) return <>{none}</>;
  return <>{children(state.data)}</>;
}

type Gate = "ready" | "waiting" | "skipped" | "failed";

/** Whether the step that makes a panel's data has run. The panel asks the server only when it has. */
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
  if (gate === "skipped") return <p className="text-sm text-slate-600">This run skipped the step that makes {what}, so there is nothing to show.</p>;
  if (gate === "failed") return <p className="text-sm text-slate-600">The step that makes {what} failed. See the steps above.</p>;
  return <p role="status" className="text-sm text-slate-600">Waiting for the step that makes {what}…</p>;
}

// ---- The map and the tree -----------------------------------------------------------------------------------------------
const MAP_TEXT = "One dot per conversation. Dots that sit close together went the same way: a similar problem, a similar device, " +
  "similar actions. The axes have no units; only closeness matters. Red dots went badly. Pick a cluster below to light it up here.";
const CLUSTERS_TEXT = "The groups the map found, worst first: how many conversations, the share that went badly, and the most common " +
  "issue. Open a cluster to see the smaller groups inside it. Pick a row to light it up on the map.";
const CONVERSATION_TEXT = "Only test and held-out conversations, which the model never learned from. Left: what the agent did, turn by " +
  "turn, and how the customer reacted; under each turn, the model's top three picks for that moment (TOP PICK is its first " +
  "choice). Right: the path the model would take from the same start, played out in the simulator. The simulator is made " +
  "up, so this shows how the model behaves, not how good it is.";
const REVIEW_TEXT = "The dry run: what the push would write to Neo4j. Each conversation gets its place on the map, its cluster and " +
  "both paths; new nodes hold the cluster tree and the replayed steps; new relationships link them. Nothing is sent until " +
  "you confirm, and the whole run can be taken back out by its id.";

/** The tree is loaded by the screen, which shares it with the last card; the map's points are loaded here. */
function MapAndTree({ runId, gate, tree }: { runId: string; gate: Gate; tree: Loaded<NaMapTree> }) {
  const ready = gate === "ready";
  const points = useLoad(ready ? () => api.naMapPoints(runId) : null, `na-points/${runId}/${ready}`);
  const [pick, setPick] = useState<NaTreeNode | null>(null);
  return (
    <>
      <Card title="The map" description={MAP_TEXT}>
        <GateText gate={gate} what="the map">
          <Panel state={points} what="The map"
            empty={(d) => (d.points.length === 0 ? <p className="text-sm text-slate-600">This run mapped no conversations.</p> : null)}>
            {(d) => <NaMap points={d.points} selected={pick} />}
          </Panel>
        </GateText>
      </Card>
      <Card title="The clusters" description={CLUSTERS_TEXT}>
        <GateText gate={gate} what="the clusters">
          <Panel state={tree} what="The cluster tree"
            empty={(d) => (d.nodes.length === 0 ? <p className="text-sm text-slate-600">This run found no clusters.</p> : null)}>
            {(d) => <NaTree nodes={d.nodes} selected={pick?.cluster_key ?? null} onSelect={setPick} />}
          </Panel>
        </GateText>
      </Card>
    </>
  );
}

// ---- One conversation ---------------------------------------------------------------------------------------------------------
type Listed = NaConversationRow & { split: "test" | "holdout" };

/** The conversation to open first: a held-out one the agent lost and the replay did not, else any held-out, else the first. */
export function defaultConversation(rows: Listed[]): Listed | null {
  return rows.find((r) => r.split === "holdout" && r.defeat && r.replay_defeat === false)
    ?? rows.find((r) => r.split === "holdout") ?? rows[0] ?? null;
}

function OneConversation({ runId, gate, onOpen }: { runId: string; gate: Gate; onOpen: (id: string | null) => void }) {
  const ready = gate === "ready";
  const list = useLoad<Listed[]>(ready ? async () => {
    const [test, holdout] = await Promise.all([api.naConversations(runId, "test"), api.naConversations(runId, "holdout")]);
    return [
      ...holdout.conversations.map((c): Listed => ({ ...c, split: "holdout" })),
      ...test.conversations.map((c): Listed => ({ ...c, split: "test" })),
    ];
  } : null, `na-conversations/${runId}/${ready}`);
  const [chosen, setChosen] = useState<string | null>(null);
  const rows = list.data ?? [];
  const id = (chosen !== null && rows.some((r) => r.conversation_id === chosen) ? chosen : null)
    ?? defaultConversation(rows)?.conversation_id ?? null;
  const detail = useLoad(id ? () => api.naConversation(runId, id) : null, `na-conversation/${runId}/${id}`);
  useEffect(() => { onOpen(id); }, [id, onOpen]); // the last card names the conversation open here
  return (
    <Card title="One conversation" description={CONVERSATION_TEXT}>
      <GateText gate={gate} what="the replays">
        <Panel state={list} what="The conversations"
          empty={(d) => (d.length === 0 ? <p className="text-sm text-slate-600">This run has no test or held-out conversations.</p> : null)}>
          {(d) => (
            <div className="space-y-4">
              <Field as="select" label="Conversation" value={id ?? ""} onChange={(e) => setChosen(e.target.value)}>
                {d.map((r) => (
                  <option key={r.conversation_id} value={r.conversation_id}>
                    {r.conversation_id} · {r.issue} · {outcomeText(r.outcome)} · {r.split === "holdout" ? "held out" : "test"}
                  </option>
                ))}
              </Field>
              {detail.error ? (
                <Notice kind="error" title="The conversation did not load">
                  <p>{detail.error}</p>
                  <div className="mt-3"><Button onClick={detail.reload}>Try again</Button></div>
                </Notice>
              ) : !detail.data
                ? <p role="status" className="text-sm text-slate-600">Loading the conversation…</p>
                : <NaConversationView detail={detail.data} />}
            </div>
          )}
        </Panel>
      </GateText>
    </Card>
  );
}

// ---- Review and push ----------------------------------------------------------------------------------------------------------
const PLAN_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Entity" },
  { key: "kind", header: "Kind" },
  { key: "total", header: "Rows planned", align: "right", render: (e) => formatInt(e.total) },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
];
const RESULT_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Entity" },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
  { key: "landed", header: "Landed", render: (e) => (e.landed ? "Yes" : <span className="font-medium text-red-800">No</span>) },
  { key: "error", header: "Error", render: (e) => e.error ?? "" },
];

/** The one sentence of what a push writes. Every number is the plan's. */
export function pushSentence(plan: PushEntity[]): string {
  const sum = (kind: string) => plan.filter((e) => e.kind === kind).reduce((n, e) => n + e.total, 0);
  const created = plan.reduce((n, e) => n + e.created, 0), updated = plan.reduce((n, e) => n + e.updated, 0);
  return `This push writes ${plural(sum("node"), "node")} and ${plural(sum("relationship"), "relationship")} to the master graph ` +
    `(${formatInt(created)} new, ${formatInt(updated)} updated) and deletes nothing.`;
}

function ReviewAndPush({ runId, gate, onPushed }: { runId: string; gate: Gate; onPushed: (result: PushResult) => void }) {
  const ready = gate === "ready";
  const review = useLoad<NextActionReview>(ready ? () => api.naReview(runId) : null, `na-review/${runId}/${ready}`);
  const [asking, setAsking] = useState(false);
  const [pushing, setPushing] = useState(false);
  const inFlight = useRef(false); // set at once, so a second click in the same instant cannot send a second push
  const [result, setResult] = useState<PushResult | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const confirmed = async () => {
    if (inFlight.current) return;
    inFlight.current = true; setPushing(true); setAsking(false); setFailed(null);
    try {
      const pushed = await api.naPush(runId, true); // the only place this screen writes to the master graph
      setResult(pushed);
      onPushed(pushed);
    } catch (e) {
      setFailed(errorMessage(e));
    } finally {
      inFlight.current = false; setPushing(false);
    }
  };

  return (
    <Card title="Review and push" description={REVIEW_TEXT}>
      <GateText gate={gate} what="the review">
        <Panel state={review} what="The review"
          empty={(d) => (d.plan.length === 0 ? <p className="text-sm text-slate-600">The dry run lists nothing to send.</p> : null)}>
          {(d) => {
            const missing = Object.entries(d.missing_on_master).filter(([, n]) => n > 0);
            const sentence = pushSentence(d.plan);
            const nodes = d.plan.filter((e) => e.kind === "node"), rels = d.plan.filter((e) => e.kind !== "node");
            return (
              <div className="space-y-4">
                <p className="text-lg font-semibold text-slate-900">{sentence}</p>
                <Table columns={PLAN_COLUMNS} rows={d.plan} rowKey={(e) => e.entity} caption="What the push would write" />
                <details className="rounded-md border border-slate-200">
                  <summary className="cursor-pointer px-4 py-2 text-sm font-medium text-slate-800 focus-visible:outline-2 focus-visible:outline-indigo-600">
                    The dry run, as Relate printed it
                  </summary>
                  <pre tabIndex={0} aria-label="Output of the dry run"
                    className="max-h-96 overflow-auto border-t border-slate-200 bg-slate-50 p-4 font-mono text-sm leading-relaxed text-slate-800">
                    {d.plan_text || "The dry run printed nothing."}
                  </pre>
                </details>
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
                {!result && (
                  <div className="flex flex-wrap items-center gap-3">
                    <Button variant="primary" busy={pushing} disabled={missing.length > 0} onClick={() => setAsking(true)}>
                      Push to the master graph
                    </Button>
                    {pushing && <span role="status" className="text-sm text-slate-600">Sending to the master graph.</span>}
                  </div>
                )}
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
                    <Table columns={RESULT_COLUMNS} rows={result.entities} rowKey={(e) => e.entity} caption="What landed" />
                  </>
                )}
                <ConfirmDialog open={asking} onCancel={() => setAsking(false)} onConfirm={confirmed}
                  title="Push to the master graph?" confirmLabel="Confirm and push">
                  <p className="font-medium text-slate-900">{sentence}</p>
                  <p>It writes these nodes: {nodes.map((e) => e.entity).join(", ")}.</p>
                  <p>And these relationships: {rels.map((e) => e.entity).join("; ")}.</p>
                  <ul className="list-disc space-y-1 pl-5">
                    <li><span className="font-medium text-slate-900">Nothing is deleted</span> on the master graph. A push never deletes.</li>
                    <li>Everything carries run id <code>{d.run_id}</code>. Pushing the same run twice changes nothing the second time.</li>
                  </ul>
                </ConfirmDialog>
              </div>
            );
          }}
        </Panel>
      </GateText>
    </Card>
  );
}

// ---- The screen ---------------------------------------------------------------------------------------------------------------
export const PURPOSE = "A worked example on made-up data: help-desk conversations between a support agent and customers about their " +
  "devices. The lab maps them so you can see which kinds go badly, learns which action the agent should take next, and " +
  "replays the conversations it never saw to show the path it would take. Nothing is written to Neo4j until a person confirms.";

/** "How to read this page": the cards top to bottom, the same words as demo/next-action/README.md. Always shown. */
export const READING_GUIDE: readonly (readonly [string, string])[] = [
  ["The run", "each step the lab took, from pulling the conversations out of Neo4j to the dry run of the push."],
  ["The map", "one dot per conversation. Dots close together went the same way. Red dots went badly."],
  ["The clusters", "the groups the map found, worst first. Pick one to light it up on the map; open it for its smaller groups."],
  ["One conversation", "what the agent did beside the path the model would take from the same start."],
  ["Review and push", "what would be written back to Neo4j. Nothing is sent until you confirm."],
  ["Check it in Neo4j", "after the push, the same tree, map and paths in Bloom or Neo4j Browser."],
];

function ReadingGuide() {
  const id = useId();
  return (
    <section aria-labelledby={id} className="-mt-2 text-sm text-slate-600">
      <h2 id={id} className="font-medium text-slate-800">How to read this page</h2>
      <ol className="mt-1 list-decimal space-y-0.5 pl-5">
        {READING_GUIDE.map(([name, text]) => (
          <li key={name}><span className="font-medium text-slate-900">{name}</span>: {text}</li>
        ))}
      </ol>
    </section>
  );
}

/** The push total of a confirmed push, as the server's push step counts it: every row of every entity. */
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
  const runId = given ?? runs.data?.runs[0]?.run_id ?? null; // the address first, else the newest run
  const chooseRun = (id: string) => setParams((p) => { const n = new URLSearchParams(p); n.set("run", id); return n; });

  // The run on screen is always in the address (beside ?mock= and the rest), and is what the menu's link carries.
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
      chooseRun(run_id);
      setRound((r) => r + 1);
    } catch (e) {
      setStartProblem(errorMessage(e));
    } finally {
      setStarting(false);
    }
  };

  // A push confirmed on this screen: the manifest is asked again, and until it says so the push step reads as done.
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

  // The list of runs is asked again once each time the run on screen changes status in the polled manifest (running to
  // done, or to failed), as after a push confirmed here, so the selector never reads "running" for a finished run. The
  // status last reloaded for is remembered, never the list's own, so a list that disagrees cannot make it loop.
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
    return { ...seenManifest, steps: seenManifest.steps.map((s): Step => (s.name === "push" && s.status !== "done"
      ? { ...s, status: "done", counts: { rows: pushedRows(pushedHere) }, note: null } : s)) };
  }, [seenManifest, pushedHere]);
  const error = problem && problem.id === runId ? problem.text : null;
  const list = runs.data?.runs ?? [];
  const startButton = <Button variant="primary" busy={starting} onClick={start}>Start a run</Button>;
  const gates = useMemo(() => ({
    map: stepGate(manifest, "map"), evaluate: stepGate(manifest, "evaluate"), review: stepGate(manifest, "review"),
  }), [manifest]);
  const steps = manifest ? stepsOf(manifest) : [];
  const treeReady = gates.map === "ready" && runId !== null;
  const tree = useLoad<NaMapTree>(treeReady ? () => api.naMapTree(runId!) : null, `na-tree/${runId}/${treeReady}`);
  const pushed = steps.some((s) => s.name === "push" && s.status === "done");
  const stage = manifest?.steps.find((s) => s.name === "stage" && s.status === "done")?.counts ?? null;
  const conversation = openConversation && openConversation.id === runId ? openConversation.conversation : null;

  return (
    <Page title="Next action" purpose={PURPOSE}>
      <ReadingGuide />
      <Card title="The run">
        {runs.error ? (
          <Notice kind="error" title="The list of runs did not load">
            <p>{runs.error}</p>
            <div className="mt-3"><Button onClick={runs.reload}>Try again</Button></div>
          </Notice>
        ) : runs.loading ? <p role="status" className="text-sm text-slate-600">Loading the runs…</p>
          : list.length === 0 && !runId ? (
            <div className="space-y-3">
              <Notice kind="info" title="No runs yet">There are no next action runs yet. Start one to map the conversations.</Notice>
              <div>{startButton}</div>
            </div>
          ) : (
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-64 flex-1">
                <Field as="select" label="Run" value={runId ?? ""} onChange={(e) => chooseRun(e.target.value)}>
                  {runId && !list.some((r) => r.run_id === runId) && <option value={runId}>{runId}</option>}
                  {list.map((r) => <option key={r.run_id} value={r.run_id}>{runText(r)}</option>)}
                </Field>
              </div>
              {startButton}
            </div>
          )}
        {startProblem && <Notice kind="error" title="The run did not start"><p>{startProblem}</p></Notice>}
        {runId && error && (
          <Notice kind="error" title="The lab did not answer for this run">
            <p>{error}</p>
            <div className="mt-3"><Button onClick={() => setRound((r) => r + 1)}>Try again</Button></div>
          </Notice>
        )}
        {runId && !manifest && !error && <p role="status" className="text-sm text-slate-600">Loading run {runId}…</p>}
        {manifest && (
          <>
            <p role="status" className="text-sm text-slate-600">
              Run <code className="text-slate-900">{manifest.run_id}</code>{" · "}
              {formatInt(steps.filter((s) => s.status === "done").length)} of {formatInt(steps.length)} steps done
            </p>
            <Steps steps={steps} finished={manifest.status === "done" || manifest.status === "failed"} />
          </>
        )}
      </Card>

      {runId && manifest && (
        <>
          <MapAndTree key={`map-${runId}`} runId={runId} gate={gates.map} tree={tree} />
          <OneConversation key={`conversation-${runId}`} runId={runId} gate={gates.evaluate} onOpen={onOpen} />
          <ReviewAndPush key={`review-${runId}`} runId={runId} gate={gates.review} onPushed={onPushed} />
          <NaCheck key={`check-${runId}`} runId={runId} pushed={pushed} tree={tree.data?.nodes ?? null} stage={stage}
            conversationId={conversation} />
        </>
      )}
    </Page>
  );
}
