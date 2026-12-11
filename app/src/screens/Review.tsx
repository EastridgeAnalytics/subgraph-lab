// Review and push (pages 01 and 06): high-contrast Eastridge Navy checkpoint banner with Push right at the top,
// followed by KPI stats, dry-run diff tables, and two-click ConfirmDialog (Cancel focused by default).
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { ConnectResult, Delta, PushEntity, PushResult, Review as ReviewData } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { errorMessage, errorStatus, formatInt, formatMB } from "../components/format";
import { NoRunNotice, useRunRef } from "../components/RunRef";
import { formatWhen } from "../components/score";
import { Button, Card, Notice, Page, Stat, Table, type Column } from "../components/ui";

const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${n === 1 ? one : many}`;

export function summarySentence(d: Delta): string {
  return `This push adds ${plural(d.new_alerts, "alert")} and ${plural(d.new_communities, "community", "communities")}, ` +
    `updates scores on ${plural(d.accounts_scored, "account")}, and deletes nothing.`;
}

const entityName = (e: PushEntity) => `${e.entity} (${e.kind})`;
const linkClass = "font-semibold text-[#08223b] underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]";

const KIND_TITLES: Record<string, string> = { node: "Nodes", relationship: "Relationships" };
function groupByKind(plan: PushEntity[]): { kind: string; title: string; rows: PushEntity[] }[] {
  const kinds = [...new Set(plan.map((e) => e.kind))].sort((a, b) => {
    const rank = (k: string) => (k === "node" ? 0 : k === "relationship" ? 1 : 2);
    return rank(a) - rank(b);
  });
  return kinds.map((kind) => ({
    kind, title: KIND_TITLES[kind] ?? `Other: ${kind}`, rows: plan.filter((e) => e.kind === kind),
  }));
}

const PLAN_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Entity", render: (e) => <code className="font-mono text-[13px] text-[#08223b]">{e.entity}</code> },
  { key: "total", header: "Total", align: "right", render: (e) => formatInt(e.total) },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
  {
    key: "skipped", header: "Skipped", align: "right",
    render: (e) => (e.skipped > 0 ? <span className="font-semibold text-[#8a5b08]">{formatInt(e.skipped)}</span> : formatInt(e.skipped)),
  },
  { key: "batches", header: "Batches", align: "right", render: (e) => formatInt(e.batches) },
];

const RESULT_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Entity", render: entityName },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
  { key: "landed", header: "Landed", render: (e) => (e.landed ? <span className="font-semibold text-[#059669]">Yes</span> : <span className="font-semibold text-[#dc2626]">No</span>) },
  { key: "error", header: "Error", render: (e) => e.error ?? "" },
];

const bucketStart = (b: string) => { const n = parseFloat(b); return Number.isNaN(n) ? Infinity : n; };
function ScoreChanges({ changes }: { changes: Record<string, number> }) {
  const rows = Object.entries(changes)
    .sort(([a], [b]) => bucketStart(a) - bucketStart(b) || (a < b ? -1 : a > b ? 1 : 0))
    .map(([bucket, accounts]) => ({ bucket, accounts }));
  const max = Math.max(1, ...rows.map((r) => r.accounts));
  const columns: Column<(typeof rows)[number]>[] = [
    { key: "bucket", header: "Score moved by" },
    {
      key: "accounts", header: "Accounts",
      render: (r) => (
        <div className="flex items-center gap-3">
          <div className="h-2.5 min-w-32 flex-1 rounded-full bg-[#e2e8f0]" aria-hidden="true">
            <div className="h-2.5 rounded-full bg-[#08223b]" style={{ width: `${r.accounts > 0 ? Math.max(2, (r.accounts / max) * 100) : 0}%` }} />
          </div>
          <span className="w-20 shrink-0 text-right tabular-nums font-semibold text-[#08223b]">{formatInt(r.accounts)}</span>
        </div>
      ),
    },
  ];
  return <Table columns={columns} rows={rows} rowKey={(r) => r.bucket} caption="Accounts by how far their score moved"
    empty="No account scores moved." />;
}

function targetText(t: { result: ConnectResult } | { problem: string } | null): string | null {
  if (!t) return null;
  if ("problem" in t) return `The lab could not say which graph is connected: ${t.problem}`;
  if (!t.result.ok) return `The lab could not confirm the connection: ${t.result.message}`;
  return t.result.query_uri ? `Master graph: ${t.result.query_uri}` : "Master graph: the one the lab is connected to";
}

type Asking = "push" | "resume" | null;

export default function Review() {
  const { runId, invalid, withRun } = useRunRef();

  const [loaded, setLoaded] = useState<{ id: string; review: ReviewData } | null>(null);
  const [problem, setProblem] = useState<{ id: string; text: string; status: number | null } | null>(null);
  const [round, setRound] = useState(0);
  const [connection, setConnection] = useState<{ result: ConnectResult } | { problem: string } | null>(null);
  const [asking, setAsking] = useState<Asking>(null);
  const [pushing, setPushing] = useState(false);
  const inFlight = useRef(false);
  const [outcome, setOutcome] = useState<{ id: string; result: PushResult } | null>(null);
  const [pushProblem, setPushProblem] = useState<{ id: string; text: string } | null>(null);

  useEffect(() => {
    if (!runId) return;
    let live = true;
    setProblem(null);
    api.review(runId)
      .then((review) => { if (live) setLoaded({ id: runId, review }); })
      .catch((e) => { if (live) setProblem({ id: runId, text: errorMessage(e), status: errorStatus(e) }); });
    return () => { live = false; };
  }, [runId, round]);

  const hasRun = runId !== null;
  useEffect(() => {
    if (!hasRun) return;
    let live = true;
    api.connection()
      .then((result) => { if (live) setConnection({ result }); })
      .catch((e) => { if (live) setConnection({ problem: errorMessage(e) }); });
    return () => { live = false; };
  }, [hasRun]);

  const confirmed = async () => {
    if (!runId || inFlight.current) return;
    inFlight.current = true; setPushing(true); setAsking(null); setPushProblem(null);
    try {
      const result = await api.push(runId, true);
      setOutcome({ id: runId, result });
    } catch (e) {
      setPushProblem({ id: runId, text: errorMessage(e) });
    } finally {
      inFlight.current = false; setPushing(false);
    }
  };

  const purpose = "See exactly what will be written to the master graph, then confirm once. Nothing is ever deleted.";
  if (!runId) return <Page title="Review and push" purpose={purpose}><NoRunNotice screen="/review" invalid={invalid} /></Page>;
  if (problem?.id === runId && problem.status === 404) {
    return <Page title="Review and push" purpose={purpose}><NoRunNotice screen="/review" gone={runId} /></Page>;
  }

  const review = loaded && loaded.id === runId ? loaded.review : null;
  const error = problem && problem.id === runId ? problem.text : null;
  const result = outcome && outcome.id === runId ? outcome.result : null;
  const failedPush = pushProblem && pushProblem.id === runId ? pushProblem.text : null;
  const target = targetText(connection);

  if (!review) {
    return (
      <Page title="Review and push" purpose={purpose}>
        {error ? (
          <Notice kind="error" title="The review did not load">
            <p>{error}</p>
            <div className="mt-3"><Button size="sm" onClick={() => setRound((r) => r + 1)}>Try again</Button></div>
          </Notice>
        ) : <p role="status" className="text-sm text-[#526277]">Loading the review for run {runId}...</p>}
      </Page>
    );
  }

  const { delta, plan } = review;
  const sentence = summarySentence(delta);
  const groups = groupByKind(plan);
  const pushed = result?.pushed === true;
  const partial = result !== null && !result.pushed;
  const notLanded = partial ? result.entities.filter((e) => !e.landed) : [];
  const created = result ? result.entities.reduce((n, e) => n + e.created, 0) : 0;
  const updated = result ? result.entities.reduce((n, e) => n + e.updated, 0) : 0;

  return (
    <Page title="Review and push" purpose={purpose}>
      {/* High-contrast Eastridge Navy Checkpoint Banner right at the top */}
      <section aria-label="What this push will do"
        className="flex flex-wrap items-center justify-between gap-5 rounded-2xl bg-[#08223b] px-6 py-6 text-white">
        <div className="max-w-2xl space-y-1.5">
          <p className="font-display text-xl font-bold tracking-[-0.02em] text-white">{sentence}</p>
          <p className="text-sm text-white/75">
            Run <code className="font-mono text-[#ffd36a]">{review.run_id}</code>
            {target && <> · {target}</>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {!result && (
            <Button variant="gold" busy={pushing} onClick={() => setAsking("push")} className="min-h-11 px-5">
              Push to the master graph
            </Button>
          )}
          {pushed && (
            <span className="rounded-full bg-[#ecfdf5] px-3.5 py-1.5 text-sm font-semibold text-[#059669]">
              ✓ Pushed to Neo4j
            </span>
          )}
          {partial && (
            <Button variant="gold" busy={pushing} onClick={() => setAsking("resume")} className="min-h-11 px-5">
              Resume push
            </Button>
          )}
        </div>
      </section>

      {pushing && (
        <Notice kind="info">Sending to the master graph. This can take a while for a large run.</Notice>
      )}

      {review.push_requested_at && !pushed && (
        <Notice kind="info" title="An agent asked for this push">
          It asked at {formatWhen(review.push_requested_at)}. Nothing has been sent. The push waits for you to read
          the review and confirm it above.
        </Notice>
      )}

      {delta.missing_remote_keys > 0 && (
        <Notice kind="warning" title="Some accounts are not on the master graph">
          {formatInt(delta.missing_remote_keys)} of the {formatInt(delta.sampled)} accounts the lab sampled were not found there.
          The push merges on keys, and a merge creates a node when its key is not found, so this push may create those
          accounts with only their key and risk scores.
        </Notice>
      )}

      {failedPush && (
        <Notice kind="error" title="The push request failed">
          <p>{failedPush}</p>
          <p className="mt-1">Nothing is deleted on the master graph. The lab keeps a manifest of what landed, so pushing again sends only the rest.</p>
        </Notice>
      )}

      {pushed && result && (
        <Card title="Push complete">
          <Notice kind="success" title={result.resumed ? "Pushed. The push resumed and finished." : "Pushed to the master graph"}>
            <p>{result.message}</p>
            <p className="mt-1">
              {plural(result.entities.length, "entity", "entities")} landed: {formatInt(created)} created, {formatInt(updated)} updated.
              Nothing was deleted.
            </p>
            <p className="mt-2"><Link to={withRun("/results")} className={linkClass}>Go to Results</Link></p>
          </Notice>
          <Table columns={RESULT_COLUMNS} rows={result.entities} rowKey={entityName} caption="What landed" />
        </Card>
      )}

      {partial && result && (
        <Card title="Push stopped part way">
          <Notice kind="error" title="The push stopped part way. Nothing was deleted.">
            <p>{result.message}</p>
            <p className="mt-2 font-semibold">Did not land:</p>
            {notLanded.length > 0 ? (
              <ul className="list-disc pl-5">
                {notLanded.map((e) => <li key={entityName(e)}>{entityName(e)}: {e.error || "the lab gave no reason"}</li>)}
              </ul>
            ) : <p>The lab did not say which entities failed.</p>}
            <p className="mt-2">The rest landed. A resume sends what did not, and a batch sent twice is harmless because the merge is keyed.</p>
          </Notice>
          <Table columns={RESULT_COLUMNS} rows={result.entities} rowKey={entityName} caption="What landed so far" />
        </Card>
      )}

      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3 lg:grid-cols-6">
        <Stat label="New alerts" value={formatInt(delta.new_alerts)} />
        <Stat label="New communities" value={formatInt(delta.new_communities)} />
        <Stat label="Accounts scored" value={formatInt(delta.accounts_scored)} />
        <Stat label="Vectors" value={formatInt(delta.vectors)} />
        <Stat label="Dispositions" value={formatInt(delta.dispositions)} />
        <Stat label="Deletions" value="0" accent="emerald" hint={`~${formatMB(delta.bytes_estimate)}`} />
      </div>

      <Card title="The plan" description={
        "What relate push --dry-run would send. Created is the plan, not a comparison with the master graph, " +
        "so some of those may already be there. The delta above is the comparison."}>
        {groups.length === 0 && <Table columns={PLAN_COLUMNS} rows={[]} caption="The plan" empty="The dry run lists nothing to send." />}
        {groups.map((g) => (
          <div key={g.kind} className="space-y-2">
            <h3 className="text-sm font-semibold text-[#08223b]">{g.title}</h3>
            <Table columns={PLAN_COLUMNS} rows={g.rows} rowKey={(e) => e.entity} caption={`The plan: ${g.title.toLowerCase()}`} />
          </div>
        ))}
        {plan.some((e) => e.skipped > 0) && (
          <p className="text-sm text-[#526277]">Skipped is what the push leaves out, for example a label with no key. Nothing is guessed.</p>
        )}
        <details className="rounded-xl border border-[#e2e8f0]">
          <summary className="cursor-pointer px-4 py-2.5 text-sm font-semibold text-[#08223b]">
            The dry run, as Relate printed it
          </summary>
          <pre tabIndex={0} aria-label="Output of relate push --dry-run"
            className="max-h-96 overflow-auto border-t border-[#e2e8f0] bg-[#0b1826] p-4 font-mono text-xs leading-relaxed text-slate-100">
            {review.plan_text || "The dry run printed nothing."}
          </pre>
        </details>
      </Card>

      <Card title="What changes" description="The lab's own comparison with the master graph, from a sample of its keys.">
        {delta.missing_remote_keys === 0 && (
          <p className="text-sm text-[#526277]">
            {delta.sampled > 0
              ? `All ${formatInt(delta.sampled)} sampled accounts were found on the master graph.`
              : "The lab did not sample the master graph for missing keys."}
          </p>
        )}
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-[#08223b]">Score changes, by how far a score moved</h3>
          <ScoreChanges changes={delta.score_changes} />
        </div>
      </Card>

      <ConfirmDialog open={asking !== null} onCancel={() => setAsking(null)} onConfirm={confirmed}
        title={asking === "resume" ? "Resume the push?" : "Push to the master graph?"}
        confirmLabel={asking === "resume" ? "Confirm and resume push" : "Confirm and push"}>
        {target && <p className="font-semibold text-[#08223b]">{target}</p>}
        {asking === "resume" ? (
          <>
            <p>The push stopped part way. Resuming sends what did not land:</p>
            <ul className="list-disc pl-5">
              {(notLanded.length > 0 ? notLanded : [null]).map((e) => (
                <li key={e ? entityName(e) : "unknown"}>{e ? entityName(e) : "the lab did not name them"}</li>
              ))}
            </ul>
          </>
        ) : (
          <>
            <p className="font-semibold text-[#08223b]">{sentence}</p>
            <p className="text-[#526277]">
              Also written: {plural(delta.vectors, "vector")} and {plural(delta.dispositions, "reviewer decision")}, about {formatMB(delta.bytes_estimate)} in
              all.
            </p>
          </>
        )}
        <ul className="list-disc space-y-1 pl-5 text-[#526277]">
          <li><strong className="text-[#08223b]">Nothing is deleted</strong> on the master graph. A push never deletes.</li>
          <li>Everything carries run id <code className="font-mono text-[#08223b]">{review.run_id}</code>. Pushing the same run twice changes nothing the second time.</li>
          <li>
            Before the first push the lab creates uniqueness constraints on its own labels only (Alert, RiskCommunity, LabRun),
            if they are not there yet. Never on one of your labels.
          </li>
          <li>A LabRun node is written last. If it is there, the run landed whole.</li>
        </ul>
      </ConfirmDialog>
    </Page>
  );
}
