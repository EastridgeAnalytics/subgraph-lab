// General Enrichment: unified 4-step Eastridge Atlas workflow (Slice -> Run & models -> Results -> Review and push)
// Pull any subgraph via Cypher or search into Relate, enrich with local Python GDS algorithms, inspect results,
// and write prefixed properties back to Neo4j after two-click human confirmation.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type {
  EnrichAlgorithmId, EnrichAlgorithmInfo, EnrichCheckQuery, EnrichManifest, EnrichNodeRow,
  EnrichPreset, EnrichResults, EnrichReview, EnrichRunSummary, EnrichSampleNode,
  EnrichSchemaInfo, EnrichSliceEstimate, EnrichSliceMode, PushEntity, PushResult, Step, StepStatus,
} from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type DataColumn } from "../components/DataTable";
import { EnrichmentGraph } from "../components/EnrichmentGraph";
import { errorMessage, errorStatus, formatInt, formatMB } from "../components/format";
import { ProgressBar, type ProgressTone } from "../components/Progress";
import { formatWhen } from "../components/score";
import { Button, Card, cx, Field, Notice, Page, Stat, Table, type Column } from "../components/ui";
import { useLoad } from "../components/useLoad";
import { setEnrichRunId } from "../state/enrichRun";
import { formatDuration } from "./Run";

const RUN_ID = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
const PREFIX_RE = /^[a-z][a-z0-9_]{0,20}_$/;
const POLL_MS = 900;
const IN_PROGRESS: readonly StepStatus[] = ["pending", "running"];

const DEFAULT_CYPHER = `MATCH (a)-[r]->(b)
RETURN a, r, b
LIMIT 500`;

const DEFAULT_ALGORITHMS: EnrichAlgorithmId[] = [
  "pagerank", "louvain", "betweenness", "wcc", "degree", "triangles", "node2vec",
];

const FALLBACK_ALGOS: EnrichAlgorithmInfo[] = [
  { id: "pagerank", name: "PageRank", group: "centrality", properties: ["pagerank"], description: "Influence score of each node from incoming and outgoing links." },
  { id: "louvain", name: "Louvain communities", group: "community", properties: ["community"], description: "Modularity-based community ID for each node (largest first)." },
  { id: "betweenness", name: "Betweenness centrality", group: "centrality", properties: ["betweenness"], description: "How often a node bridges shortest paths between other nodes." },
  { id: "wcc", name: "Weakly connected components", group: "community", properties: ["component"], description: "Connected island ID (largest component is 0)." },
  { id: "degree", name: "Degree centrality", group: "centrality", properties: ["degree", "degree_centrality"], description: "Connection count and normalized degree centrality." },
  { id: "triangles", name: "Triangle count & clustering", group: "community", properties: ["triangles", "clustering"], description: "Closed triangles and local clustering coefficient." },
  { id: "node2vec", name: "Node2Vec embeddings", group: "embedding", properties: ["embedding"], description: "Structural vector embedding written as a float list property." },
];

const STEP_META: Record<string, { title: string; waiting: string }> = {
  pull: { title: "Pull subgraph into Relate", waiting: "Extracts the sliced nodes and relationships into a portable local Relate store." },
  enrich: { title: "Run GDS algorithms", waiting: "Computes centrality, community, and structural embedding properties locally." },
  stage: { title: "Stage properties in push store", waiting: "Writes only keyed target nodes and prefixed enrichment properties to the push store." },
  review: { title: "Dry run against Neo4j", waiting: "Checks relate push --dry-run and verifies every customer key on the master graph." },
  push: { title: "Push to Neo4j", waiting: "Waiting for a person to confirm on Review and push." },
};

const STATUS_LABEL: Record<StepStatus, string> = { pending: "Waiting", running: "Running", done: "Done", failed: "Failed", skipped: "Skipped" };
const DOT: Record<StepStatus, string> = {
  pending: "bg-slate-300", running: "bg-[#08223b]", done: "bg-[#059669]", failed: "bg-[#dc2626]", skipped: "bg-slate-400",
};
const BAR: Record<StepStatus, { value: number | null; tone: ProgressTone }> = {
  pending: { value: 0, tone: "slate" }, running: { value: null, tone: "indigo" }, done: { value: 1, tone: "green" },
  failed: { value: 1, tone: "red" }, skipped: { value: 0, tone: "slate" },
};

const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${n === 1 ? one : many}`;

function elapsed(step: Step): number | null {
  if (!step.started_at || !step.finished_at) return null;
  const ms = Date.parse(step.finished_at) - Date.parse(step.started_at);
  return Number.isNaN(ms) ? null : Math.max(0, ms);
}

function normalizePrefix(raw: string): string {
  const s = raw.trim();
  if (!s) return "";
  return s.endsWith("_") ? s : `${s}_`;
}

export function enrichPushSentence(plan: PushEntity[], prefix: string): string {
  const total = plan.reduce((n, e) => n + e.total, 0);
  const labels = plan.length;
  return `This push updates ${plural(total, "node")} across ${plural(labels, "label")} with ${prefix}* properties, and deletes nothing.`;
}

// ---- COPYABLE CHECK QUERY CARD ------------------------------------------------------------------------------
function CheckQueryBlock({ item }: { item: EnrichCheckQuery }) {
  const [copied, setCopied] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(timer.current), []);

  const onCopy = async () => {
    clearTimeout(timer.current);
    try { await navigator.clipboard.writeText(item.cypher); setCopied("copied"); }
    catch { setCopied("failed"); }
    timer.current = setTimeout(() => setCopied("idle"), 2000);
  };

  return (
    <div className="min-w-0 space-y-2 rounded-xl border border-[#e2e8f0] bg-white p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-[#08223b]">{item.name}</h3>
        <div className="flex items-center gap-2">
          {copied === "failed" && <span className="text-xs text-[#526277]">Select and copy text.</span>}
          <Button size="sm" onClick={onCopy}>{copied === "copied" ? "Copied" : "Copy"}</Button>
        </div>
      </div>
      <pre tabIndex={0} aria-label={`Cypher for ${item.name}`}
        className="overflow-x-auto rounded-lg bg-[#0b1826] p-3 font-mono text-xs leading-relaxed text-slate-100">
        <code>{item.cypher}</code>
      </pre>
      <p className="text-[13px] text-[#526277]">{item.description}</p>
    </div>
  );
}

// ---- STEP 1: SLICE & CONFIGURE GDS --------------------------------------------------------------------------
function EnrichmentSlice({
  schema,
  starting,
  onStart,
}: {
  schema: EnrichSchemaInfo | null;
  starting: boolean;
  onStart: (payload: {
    mode: EnrichSliceMode; query: string; text: string; searchLabel: string;
    k: number; hops: number; algorithms: EnrichAlgorithmId[]; prefix: string;
    weightProperty: string | null; embeddingDim: number;
  }) => void;
}) {
  const [mode, setMode] = useState<EnrichSliceMode>("cypher");
  const [query, setQuery] = useState(DEFAULT_CYPHER);
  const [userEditedQuery, setUserEditedQuery] = useState(false);
  const [text, setText] = useState("");
  const [userEditedText, setUserEditedText] = useState(false);
  const [searchLabel, setSearchLabel] = useState("All labels");
  const [k, setK] = useState("40");
  const [hops, setHops] = useState("1");
  const [algorithms, setAlgorithms] = useState<EnrichAlgorithmId[]>(DEFAULT_ALGORITHMS);
  const [prefixInput, setPrefixInput] = useState("gds_");
  const [weightProperty, setWeightProperty] = useState("");
  const [embeddingDim, setEmbeddingDim] = useState("32");

  const [estimate, setEstimate] = useState<EnrichSliceEstimate | null>(null);
  const [estimating, setEstimating] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const presets = schema?.presets ?? [];
  const algos = schema?.algorithms?.length ? schema.algorithms : FALLBACK_ALGOS;
  const weightCandidates = useMemo(() => {
    const raw = [
      ...(estimate?.weight_property_candidates ?? []),
      ...(schema?.weight_property_candidates ?? []),
      ...(weightProperty ? [weightProperty] : []),
    ];
    return Array.from(new Set(raw));
  }, [estimate?.weight_property_candidates, schema?.weight_property_candidates, weightProperty]);

  // Seed default Cypher & search text from the live schema's presets as soon as schema arrives (unless user already typed!)
  const seededPreset = useRef(false);
  useEffect(() => {
    if (!seededPreset.current && presets.length > 0) {
      seededPreset.current = true;
      const firstCypher = presets.find((p) => p.mode === "cypher");
      if (firstCypher?.query && !userEditedQuery) setQuery(firstCypher.query);
      const firstSearch = presets.find((p) => p.mode === "search");
      if (firstSearch?.text && !userEditedText) {
        setText(firstSearch.text);
        setSearchLabel(firstSearch.search_label || "All labels");
      }
    }
  }, [presets, userEditedQuery, userEditedText]);

  const applyPreset = (p: EnrichPreset) => {
    setMode(p.mode);
    if (p.mode === "cypher" && p.query) {
      setQuery(p.query);
      setUserEditedQuery(true);
    }
    if (p.mode === "search") {
      if (p.text) setText(p.text);
      setUserEditedText(true);
      setSearchLabel(p.search_label || "All labels");
      setK(String(p.k || 40));
      setHops(String(p.hops ?? 1));
    }
    setEstimate(null);
    setProblem(null);
  };

  const toggleAlgo = (id: EnrichAlgorithmId) => {
    setAlgorithms((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const normPrefix = normalizePrefix(prefixInput);
  const prefixError = normPrefix && !PREFIX_RE.test(normPrefix)
    ? "Start with a lowercase letter and use only lowercase letters, digits, and underscores."
    : !normPrefix ? "Give a property prefix (such as gds_)." : null;

  const missingSlice = mode === "cypher"
    ? (!query.trim() ? "Write a Cypher query, or pick a preset above." : null)
    : (!text.trim() ? "Give search text to match seed nodes." : null);

  const doEstimate = async () => {
    setEstimating(true);
    setProblem(null);
    try {
      const res = await api.enrichSliceEstimate({
        mode,
        query: mode === "cypher" ? query : null,
        text: mode === "search" ? text : null,
        search_label: mode === "search" && searchLabel !== "All labels" ? searchLabel : null,
        k: mode === "search" ? (Number(k) || 40) : 40,
        hops: mode === "search" ? (Number(hops) ?? 1) : 1,
      });
      setEstimate(res);
    } catch (e) {
      setProblem(errorMessage(e));
    } finally {
      setEstimating(false);
    }
  };

  const writableCount = estimate ? Object.keys(estimate.keyed_labels).length : 0;
  const runHint = missingSlice
    ?? prefixError
    ?? (algorithms.length === 0 ? "Select at least one GDS algorithm below." : null)
    ?? (!estimate ? "Step 1: Click Estimate to preview the returned nodes and merge keys." : null)
    ?? (estimate?.over_cap ? "Slice is over the safety cap. Narrow the query first." : null)
    ?? (estimate && estimate.nodes === 0 ? "The slice matched 0 nodes." : null)
    ?? (estimate && writableCount === 0 ? "No keyed labels found in this slice to merge back onto Neo4j." : null);

  const triggerRun = () => onStart({
    mode,
    query,
    text,
    searchLabel,
    k: Number(k) || 40,
    hops: Number(hops) || 1,
    algorithms,
    prefix: normPrefix || "gds_",
    weightProperty: weightProperty.trim() || null,
    embeddingDim: Number(embeddingDim) || 32,
  });

  const sampleColumns: Column<EnrichSampleNode>[] = useMemo(() => {
    const cols: Column<EnrichSampleNode>[] = [
      {
        key: "label", header: "Label",
        render: (n) => <span className="rounded-full bg-[#e8eef6] px-2.5 py-0.5 text-xs font-semibold text-[#08223b]">{n.label}</span>,
      },
      {
        key: "key", header: "Merge key",
        render: (n) => n.key_value != null
          ? <code className="font-mono font-semibold text-[#08223b]">{String(n.key_value)}</code>
          : <span className="text-xs text-[#526277]">unkeyed</span>,
      },
      { key: "preview", header: "Properties", render: (n) => <span className="text-[#526277]">{n.preview || "-"}</span> },
    ];
    if (estimate?.mode === "search") {
      cols.push(
        { key: "score", header: "Score", align: "right", render: (n) => <span className="font-mono">{n.score != null ? n.score.toFixed(4) : "-"}</span> },
        {
          key: "found_by", header: "Matched by",
          render: (n) => (
            <div className="flex flex-wrap gap-1">
              {n.found_by.map((b) => (
                <span key={b} className={cx("rounded-full px-2 py-0.5 text-xs font-semibold",
                  b === "vector" ? "bg-[#e8eef6] text-[#08223b]" : "bg-[#fdf6e7] text-[#8a5b08]")}>
                  {b === "vector" ? "Semantic" : "Text"}
                </span>
              ))}
            </div>
          ),
        },
      );
    }
    return cols;
  }, [estimate?.mode]);

  const pctCap = estimate ? Number(((estimate.nodes / Math.max(1, estimate.cap)) * 100).toFixed(1)) : 0;

  return (
    <Page
      title="General enrichment"
      purpose="Paste any Cypher query or search to preview the subgraph, pull it into a local Relate store, run Python GDS algorithms, and write the enriched properties back to Neo4j."
    >
      {/* Card 1: Slice selector + immediate Estimate & Run enrichment buttons right beneath the query */}
      <section className="rounded-2xl border border-[#e2e8f0] bg-[#f5f7fa] p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <strong className="font-display text-base font-bold text-[#08223b]">
            1. Slice the subgraph
          </strong>
          <div role="tablist" aria-label="Enrichment slice mode" className="inline-flex rounded-full border border-[#e2e8f0] bg-white p-0.5">
            {([["cypher", "By Cypher"], ["search", "By vector / text search"]] as const).map(([id, label]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={mode === id}
                onClick={() => {
                  setMode(id);
                  if (id === "search" && !text.trim()) setText("acc_");
                  setEstimate(null);
                  setProblem(null);
                }}
                className={cx(
                  "rounded-full px-3.5 py-1.5 text-[13px] font-semibold transition-[background-color,color] duration-150",
                  mode === id ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]",
                )}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {presets.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-[#526277]">Quick presets:</span>
            {presets.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => applyPreset(p)}
                title={p.description}
                className="rounded-full border border-[#cbd5e1] bg-white px-3 py-1 text-xs font-semibold text-[#08223b] transition-[border-color,background-color] duration-150 hover:border-[#08223b] hover:bg-[#e8eef6]"
              >
                {p.title}
              </button>
            ))}
          </div>
        )}

        {mode === "cypher" ? (
          <div className="mt-4 space-y-3">
            <Field
              as="textarea"
              label="Cypher query"
              rows={6}
              value={query}
              spellCheck={false}
              onChange={(e) => { setQuery(e.target.value); setUserEditedQuery(true); setEstimate(null); }}
              className="font-mono text-[13px]"
              hint="Runs strictly read-only on Neo4j. Return nodes, relationships, or paths (including UNION queries) to pull into Relate."
            />
            {schema && Object.keys(schema.label_keys).length > 0 && (
              <p className="text-xs text-[#526277]">
                Keyed labels on Neo4j:{" "}
                <span className="font-mono text-[#08223b]">
                  {Object.entries(schema.label_keys)
                    .filter(([l]) => !["LabRun", "NextActionRun", "NextActionSeed", "EnrichmentRun", "Alert", "RiskCommunity", "MapCluster", "ReplayStep"].includes(l))
                    .slice(0, 8)
                    .map(([l, kp]) => `${l}.${kp}`)
                    .join(", ")}
                </span>
              </p>
            )}
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,1fr)_12rem]">
              <Field
                label="Search text"
                value={text}
                onChange={(e) => { setText(e.target.value); setUserEditedText(true); setEstimate(null); }}
                placeholder="Type an ID prefix, name, or keyword..."
                hint={schema && (schema.vector_indexes.length > 0 || schema.fulltext_indexes.length > 0)
                  ? `Detected ${schema.vector_indexes.length} vector and ${schema.fulltext_indexes.length} full-text indexes on Neo4j.`
                  : "Matches node properties and 1-hop context read-only on Neo4j, then expands the neighborhood."}
              />
              <Field
                as="select"
                label="Seed label"
                value={searchLabel}
                onChange={(e) => { setSearchLabel(e.target.value); setEstimate(null); }}
              >
                <option value="All labels">All keyed labels</option>
                {(schema?.labels ?? []).filter((l) => schema?.label_keys[l]).map((l) => (
                  <option key={l} value={l}>{l}</option>
                ))}
              </Field>
            </div>
            <div className="flex flex-wrap items-center gap-4 text-[13px] text-[#526277]">
              <label className="inline-flex items-center gap-1.5">
                Top seeds (k):
                <input
                  type="number"
                  min={1}
                  max={500}
                  value={k}
                  onChange={(e) => { setK(e.target.value); setEstimate(null); }}
                  className="w-16 rounded-md border border-[#cbd5e1] bg-white px-2 py-1 text-xs font-semibold text-[#0b1826]"
                />
              </label>
              <label className="inline-flex items-center gap-1.5">
                Expansion hops:
                <input
                  type="number"
                  min={0}
                  max={3}
                  value={hops}
                  onChange={(e) => { setHops(e.target.value); setEstimate(null); }}
                  className="w-14 rounded-md border border-[#cbd5e1] bg-white px-2 py-1 text-xs font-semibold text-[#0b1826]"
                />
              </label>
              <span>Safety cap: <strong className="text-[#0b1826]">200,000 nodes</strong></span>
            </div>
          </div>
        )}

        {/* Primary workflow buttons placed directly beneath the query box */}
        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-[#e2e8f0] pt-4">
          <Button
            variant={estimate ? "secondary" : "primary"}
            busy={estimating}
            disabled={missingSlice !== null || starting}
            onClick={doEstimate}
          >
            Estimate
          </Button>
          <Button
            variant={estimate && runHint === null ? "primary" : "secondary"}
            busy={starting}
            disabled={runHint !== null || estimating}
            onClick={triggerRun}
          >
            Run enrichment
          </Button>
          {runHint ? (
            <span className="text-[13px] text-[#526277]">{runHint}</span>
          ) : (
            <span className="text-[13px] font-semibold text-[#059669]">
              Ready: pull {formatInt(estimate!.nodes)} nodes into Relate and run {algorithms.length} GDS algorithms ({normPrefix}*{weightProperty ? `, weighted by ${weightProperty}` : ""}).
            </span>
          )}
        </div>

        {problem && <div className="mt-4"><Notice kind="error" title="The estimate did not come back">{problem}</Notice></div>}
      </section>

      {/* Immediate Estimate Preview directly underneath the query card */}
      {estimate && (
        <Card
          title="Estimate"
          description={estimate.note ?? "Preview of your subgraph before pulling into Relate."}
        >
          {estimate.over_cap && (
            <Notice kind="warning" title="Over the cap">
              This slice is {formatInt(estimate.nodes)} nodes and the lab will not run one over {formatInt(estimate.cap)}.
              Tighten your query or lower k/hops, then estimate again.
            </Notice>
          )}
          {estimate.unkeyed_labels.length > 0 && (
            <Notice kind="info" title="Labels without a unique key">
              {estimate.unkeyed_labels.join(", ")} will participate in graph structure during GDS computation, while only keyed labels are written back to Neo4j.
            </Notice>
          )}

          <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
            <Stat label="Nodes in slice" value={formatInt(estimate.nodes)} meter={pctCap} hint={`${pctCap}% of ${formatInt(estimate.cap)} cap`} />
            <Stat label="Relationships" value={formatInt(estimate.relationships)} />
            <Stat label="Writable labels" value={formatInt(writableCount)} hint={Object.keys(estimate.keyed_labels).join(", ") || "None"} />
            <Stat label="Estimated memory" value={formatMB(estimate.memory_bytes)} accent="emerald" hint="Local Relate footprint" />
          </div>

          {estimate.labels.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {estimate.labels.map((l) => (
                <span key={l.label} className={cx(
                  "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-semibold",
                  l.writable ? "border-[#cbd5e1] bg-[#f5f7fa] text-[#08223b]" : "border-[#e2e8f0] bg-white text-[#526277]",
                )}>
                  <span>:{l.label}</span>
                  <span className="tabular-nums text-[#526277]">{formatInt(l.count)}</span>
                  {l.key_prop && <code className="font-mono text-[11px] text-[#059669]">({l.key_prop})</code>}
                </span>
              ))}
            </div>
          )}

          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-[#08223b]">Sample nodes returned by your query</h3>
            <Table columns={sampleColumns} rows={estimate.sample_nodes} rowKey={(n, i) => `${n.label}-${String(n.key_value ?? i)}-${i}`}
              caption="Sample sliced nodes" empty="No nodes returned by this slice." />
          </div>
        </Card>
      )}

      {/* Card 2: GDS Algorithms & Write-back Prefix */}
      <Card
        title="2. GDS algorithms & write-back properties"
        description="Runs locally on the pulled Relate subgraph using NetworkX and PyTorch Geometric, with no Neo4j GDS plugin required."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" onClick={() => setAlgorithms(DEFAULT_ALGORITHMS)}>Select all</Button>
            <Button size="sm" onClick={() => setAlgorithms(["pagerank", "louvain"])}>Minimal</Button>
          </div>
        }
      >
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
          {algos.map((algo) => {
            const on = algorithms.includes(algo.id);
            const isEmb = algo.group === "embedding";
            return (
              <button
                key={algo.id}
                type="button"
                aria-pressed={on}
                onClick={() => toggleAlgo(algo.id)}
                className={cx(
                  "flex flex-col items-start gap-1.5 rounded-xl border p-3.5 text-left transition-[background-color,border-color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
                  on
                    ? isEmb ? "border-[#e8a317] bg-[#fdf6e7]" : "border-[#08223b] bg-[#f0f4fa]"
                    : "border-[#e2e8f0] bg-white hover:border-[#cbd5e1]",
                )}
              >
                <div className="flex w-full items-center justify-between gap-2">
                  <span className="font-display text-sm font-bold text-[#08223b]">{algo.name}</span>
                  <span className={cx(
                    "grid h-5 w-5 shrink-0 place-items-center rounded-md text-xs font-bold",
                    on ? "bg-[#08223b] text-white" : "border border-[#cbd5e1] bg-white text-transparent",
                  )}>
                    ✓
                  </span>
                </div>
                <p className="text-xs leading-relaxed text-[#526277]">{algo.description}</p>
                <div className="mt-auto flex flex-wrap gap-1 pt-1">
                  {algo.properties.map((prop) => (
                    <code key={prop} className="rounded bg-white/90 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#08223b] border border-[#e2e8f0]">
                      {(normPrefix || "gds_") + prop}
                    </code>
                  ))}
                </div>
              </button>
            );
          })}
        </div>

        <div className="grid grid-cols-1 gap-4 border-t border-[#e2e8f0] pt-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field
            label="Write-back property prefix"
            value={prefixInput}
            error={prefixError}
            onChange={(e) => setPrefixInput(e.target.value)}
            placeholder="gds_"
            hint="Every written property starts with this prefix, so runs stay clean and retractable."
          />
          {(algorithms.includes("pagerank") || algorithms.includes("louvain")) && (
            <Field
              as="select"
              label="Edge weight property (PageRank & Louvain)"
              value={weightProperty}
              onChange={(e) => setWeightProperty(e.target.value)}
              hint="Optional numeric relationship property; unweighted links default to 1.0."
            >
              <option value="">None (unweighted)</option>
              {weightCandidates.map((prop) => (
                <option key={prop} value={prop}>{prop}</option>
              ))}
            </Field>
          )}
          {algorithms.includes("node2vec") && (
            <Field
              as="select"
              label="Node2Vec embedding dimensions"
              value={embeddingDim}
              onChange={(e) => setEmbeddingDim(e.target.value)}
              hint="Stored as a float vector list property."
            >
              <option value="16">16 dimensions (fast)</option>
              <option value="32">32 dimensions (balanced)</option>
              <option value="64">64 dimensions (rich)</option>
            </Field>
          )}
        </div>
      </Card>
    </Page>
  );
}

// ---- STEP 2: RUN & MODELS -----------------------------------------------------------------------------------
function EnrichmentRunSteps({ manifest }: { manifest: EnrichManifest }) {
  return (
    <ol aria-label="Enrichment steps" className="-my-3 divide-y divide-[#e2e8f0]">
      {manifest.steps.map((s) => {
        const meta = STEP_META[s.name] ?? { title: s.name, waiting: "" };
        const label = STATUS_LABEL[s.status];
        const bar = BAR[s.status];
        const took = elapsed(s);
        const counts = Object.entries(s.counts);
        const featured = s.name === "enrich";
        return (
          <li key={s.name} data-step={s.name} className={cx("space-y-1.5 py-3.5", featured && "-mx-3 rounded-xl bg-[#fdf6e7]/70 px-3")}>
            <div className="grid grid-cols-1 items-center gap-x-4 gap-y-2 md:grid-cols-[minmax(0,22rem)_minmax(0,1fr)_minmax(0,8rem)]">
              <div className="flex items-center gap-2">
                <span aria-hidden="true" className={cx("h-2.5 w-2.5 shrink-0 rounded-full", DOT[s.status])} />
                <span className="font-semibold text-[#08223b]">{meta.title}</span>
              </div>
              <div className="flex items-center gap-3">
                <div className="flex-1"><ProgressBar label={meta.title} value={bar.value} tone={bar.tone} valueText={label} /></div>
                <span className={cx("w-16 shrink-0 text-[13px] font-semibold",
                  s.status === "failed" ? "text-[#dc2626]" : s.status === "done" ? "text-[#059669]" : "text-[#526277]")}>
                  {label}
                </span>
              </div>
              <div className="text-[13px] tabular-nums text-[#526277] md:text-right">{took === null ? "" : formatDuration(took)}</div>
            </div>
            {s.note ? (
              <p className={cx("pl-[1.125rem] text-sm", s.status === "failed" ? "font-medium text-[#dc2626]" : "text-[#526277]")}>{s.note}</p>
            ) : s.status === "pending" ? (
              <p className="pl-[1.125rem] text-sm text-[#526277]">{meta.waiting}</p>
            ) : null}
            {counts.length > 0 && (
              <p className="flex flex-wrap gap-x-4 gap-y-1 pl-[1.125rem] text-xs text-[#526277]">
                {counts.map(([k, v]) => (
                  <span key={k}>{k.replace(/_/g, " ")} <strong className="text-[#08223b]">{formatInt(v)}</strong></span>
                ))}
              </p>
            )}
          </li>
        );
      })}
    </ol>
  );
}

// ---- STEP 3: RESULTS ----------------------------------------------------------------------------------------
function EnrichmentResultsView({ runId, onReview }: { runId: string; onReview: () => void }) {
  const res = useLoad<EnrichResults>(() => api.enrichResults(runId), `enrich-results/${runId}`);
  const [labelFilter, setLabelFilter] = useState<string>("ALL");
  const [commFilter, setCommFilter] = useState<number | null>(null);

  const data = res.data;
  const algos = useMemo(() => new Set(data?.algorithms ?? []), [data?.algorithms]);

  const columns: DataColumn<EnrichNodeRow>[] = useMemo(() => {
    const cols: DataColumn<EnrichNodeRow>[] = [
      {
        key: "key_value", header: "Node", sortValue: (r) => String(r.key_value),
        render: (r) => (
          <div>
            <code className="font-mono font-semibold text-[#08223b]">{String(r.key_value)}</code>
            {r.props_preview && <p className="mt-0.5 text-xs text-[#526277]">{r.props_preview}</p>}
          </div>
        ),
      },
      { key: "label", header: "Label", sortValue: (r) => r.label, render: (r) => <span className="rounded-full bg-[#e8eef6] px-2.5 py-0.5 text-xs font-semibold text-[#08223b]">{r.label}</span> },
    ];
    if (algos.has("pagerank")) {
      cols.push({ key: "pagerank", header: "PageRank", align: "right", firstSort: "desc", sortValue: (r) => r.pagerank ?? null, render: (r) => <span className="font-mono tabular-nums font-semibold text-[#08223b]">{r.pagerank != null ? r.pagerank.toFixed(5) : "-"}</span> });
    }
    if (algos.has("louvain")) {
      cols.push({ key: "community", header: "Community", align: "right", sortValue: (r) => r.community ?? null, render: (r) => r.community != null ? <span className="rounded-full bg-[#fdf6e7] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#8a5b08]">#{r.community}</span> : "-" });
    }
    if (algos.has("betweenness")) {
      cols.push({ key: "betweenness", header: "Betweenness", align: "right", firstSort: "desc", sortValue: (r) => r.betweenness ?? null, render: (r) => <span className="font-mono tabular-nums">{r.betweenness != null ? r.betweenness.toFixed(4) : "-"}</span> });
    }
    if (algos.has("wcc")) {
      cols.push({ key: "component", header: "Component", align: "right", sortValue: (r) => r.component ?? null, render: (r) => r.component != null ? <span className="font-mono text-xs text-[#526277]">#{r.component}</span> : "-" });
    }
    if (algos.has("degree")) {
      cols.push({ key: "degree", header: "Degree", align: "right", firstSort: "desc", sortValue: (r) => r.degree ?? null, render: (r) => <span className="tabular-nums font-semibold text-[#08223b]">{r.degree ?? "-"}</span> });
    }
    if (algos.has("triangles")) {
      cols.push({ key: "triangles", header: "Triangles", align: "right", firstSort: "desc", sortValue: (r) => r.triangles ?? null, render: (r) => <span className="tabular-nums">{r.triangles ?? "-"}</span> });
    }
    if (algos.has("node2vec")) {
      cols.push({
        key: "embedding", header: "Embedding",
        render: (r) => r.embedding_dim
          ? <span className="font-mono text-xs text-[#526277]" title={r.embedding_preview ?? ""}>{r.embedding_dim}d {r.embedding_preview ?? ""}</span>
          : "-",
      });
    }
    return cols;
  }, [algos]);

  if (res.error) {
    return (
      <Notice kind="error" title="Enrichment results did not load">
        <p>{res.error}</p>
        <div className="mt-3"><Button size="sm" onClick={res.reload}>Try again</Button></div>
      </Notice>
    );
  }
  if (!data) return <p role="status" className="text-sm text-[#526277]">Loading enriched results...</p>;

  const labels = Object.keys(data.label_keys);
  const filteredNodes = data.nodes.filter((r) =>
    (labelFilter === "ALL" || r.label === labelFilter)
    && (commFilter === null || r.community === commFilter),
  );

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
        <Stat label="Nodes enriched" value={formatInt(data.enriched_nodes)} hint={`Prefix ${data.prefix}* on ${labels.join(", ")}`} />
        <Stat label="Communities (Louvain)" value={data.communities_count != null ? formatInt(data.communities_count) : "-"}
          hint={data.components_count != null ? `${formatInt(data.components_count)} connected components` : undefined} />
        <Stat label="Top PageRank" value={data.max_pagerank != null ? data.max_pagerank.toFixed(4) : "-"} accent="crimson"
          hint={`${formatInt(data.total_relationships)} relationships${data.weight_property ? ` · weighted by ${data.weight_property}` : " analyzed"}`} />
        <Stat label="Node2Vec vector" value={data.embedding_dim != null ? `${data.embedding_dim}-dim` : "Off"} accent="emerald"
          hint={`${data.algorithms.length} algorithms staged`} />
      </div>

      {/* 2-column stage: Basic Midnight Subgraph Preview + Bridgr ribbon beside Community Breakdown */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(320px,420px)] lg:items-start">
        <EnrichmentGraph nodes={data.graph_nodes} edges={data.graph_edges} totalNodes={data.total_nodes} />

        <Card
          title="Communities & structure"
          tone="surface"
          description={data.communities.length > 0 ? "Largest Louvain communities first. Click one to filter the node table below." : "Algorithm breakdown across this subgraph."}
          actions={commFilter !== null ? <Button size="sm" onClick={() => setCommFilter(null)}>Show all</Button> : undefined}
        >
          {data.communities.length > 0 ? (
            <ul className="max-h-[410px] space-y-2 overflow-y-auto pr-1">
              {data.communities.map((c) => {
                const active = commFilter === c.community;
                return (
                  <li key={c.community}>
                    <button
                      type="button"
                      aria-pressed={active}
                      onClick={() => setCommFilter((cur) => (cur === c.community ? null : c.community))}
                      className={cx(
                        "flex w-full items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition-[background-color,border-color] duration-150",
                        active ? "border-[#e8a317] bg-[#fdf6e7]" : "border-[#e2e8f0] bg-white hover:border-[#cbd5e1]",
                      )}
                    >
                      <div>
                        <p className="font-display text-sm font-bold text-[#08223b]">Community #{c.community}</p>
                        <p className="text-xs text-[#526277]">
                          Top node <code className="font-mono text-[#08223b]">{c.top_node}</code> · mostly {c.top_label}
                        </p>
                      </div>
                      <div className="text-right tabular-nums">
                        <p className="text-sm font-bold text-[#08223b]">{plural(c.size, "node")}</p>
                        {c.mean_pagerank != null && <p className="text-xs text-[#526277]">avg PR {c.mean_pagerank.toFixed(4)}</p>}
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-sm text-[#526277]">
              Enable Louvain communities on Slice to partition the subgraph into communities.
            </p>
          )}
          <div className="border-t border-[#e2e8f0] pt-3">
            <Button variant="primary" className="w-full" onClick={onReview}>Review and push &rarr;</Button>
          </div>
        </Card>
      </div>

      {/* Enriched Nodes Table */}
      <Card
        title="Enriched nodes"
        description={`Computed ${data.prefix}* properties (and original node properties) ready to write back to Neo4j.`}
        actions={
          labels.length > 1 ? (
            <div className="flex flex-wrap gap-1.5">
              {["ALL", ...labels].map((lbl) => (
                <button
                  key={lbl}
                  type="button"
                  onClick={() => setLabelFilter(lbl)}
                  className={cx(
                    "rounded-full border px-3 py-1 text-xs font-semibold",
                    labelFilter === lbl ? "border-[#08223b] bg-[#08223b] text-white" : "border-[#cbd5e1] bg-white text-[#526277]",
                  )}
                >
                  {lbl === "ALL" ? "All labels" : lbl}
                </button>
              ))}
            </div>
          ) : undefined
        }
      >
        <DataTable
          columns={columns}
          rows={filteredNodes}
          rowKey={(r) => r.node_id}
          caption="Enriched nodes and GDS properties"
          noun="nodes"
          initialSort={algos.has("pagerank") ? { key: "pagerank", dir: "desc" } : algos.has("degree") ? { key: "degree", dir: "desc" } : undefined}
          empty="No enriched nodes match the current filter."
        />
      </Card>
    </div>
  );
}

// ---- STEP 4: REVIEW AND PUSH --------------------------------------------------------------------------------
const PLAN_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Label", render: (e) => <code className="font-mono text-[13px] font-semibold text-[#08223b]">{e.entity}</code> },
  { key: "kind", header: "Kind" },
  { key: "total", header: "Rows planned", align: "right", render: (e) => formatInt(e.total) },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
];

const RESULT_COLUMNS: Column<PushEntity>[] = [
  { key: "entity", header: "Label", render: (e) => <code className="font-mono text-[13px] text-[#08223b]">{e.entity}</code> },
  { key: "created", header: "Created", align: "right", render: (e) => formatInt(e.created) },
  { key: "updated", header: "Updated", align: "right", render: (e) => formatInt(e.updated) },
  { key: "landed", header: "Landed", render: (e) => (e.landed ? <span className="font-semibold text-[#059669]">Yes</span> : <span className="font-semibold text-[#dc2626]">No</span>) },
  { key: "error", header: "Error", render: (e) => e.error ?? "" },
];

function EnrichmentReviewView({ runId, pushedAlready, onPushed }: {
  runId: string; pushedAlready: boolean; onPushed: (r: PushResult) => void;
}) {
  const rev = useLoad<EnrichReview>(() => api.enrichReview(runId), `enrich-review/${runId}`);
  const [asking, setAsking] = useState(false);
  const [pushing, setPushing] = useState(false);
  const inFlight = useRef(false);
  const [result, setResult] = useState<PushResult | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  const confirmed = async () => {
    if (inFlight.current) return;
    inFlight.current = true; setPushing(true); setAsking(false); setFailed(null);
    try {
      const pushed = await api.enrichPush(runId, true);
      setResult(pushed);
      onPushed(pushed);
    } catch (e) {
      setFailed(errorMessage(e));
    } finally {
      inFlight.current = false; setPushing(false);
    }
  };

  if (rev.error) {
    return (
      <Notice kind="error" title="The review did not load">
        <p>{rev.error}</p>
        <div className="mt-3"><Button size="sm" onClick={rev.reload}>Try again</Button></div>
      </Notice>
    );
  }
  if (!rev.data) return <p role="status" className="text-sm text-[#526277]">Running dry-run review against Neo4j...</p>;

  const d = rev.data;
  const missing = Object.entries(d.missing_on_master).filter(([, n]) => n > 0);
  const sentence = enrichPushSentence(d.plan, d.prefix);
  const totalNodes = d.plan.reduce((n, e) => n + e.total, 0);
  const isDone = pushedAlready || Boolean(result?.pushed);

  return (
    <div className="space-y-6">
      <section aria-label="What this push will do"
        className="flex flex-wrap items-center justify-between gap-5 rounded-2xl bg-[#08223b] px-6 py-6 text-white">
        <div className="max-w-2xl space-y-1.5">
          <p className="font-display text-xl font-bold tracking-[-0.02em] text-white">{sentence}</p>
          <p className="text-sm text-white/75">
            Run <code className="font-mono text-[#ffd36a]">{d.run_id}</code> · Every property carries <code className="font-mono text-[#ffd36a]">{d.prefix}run_id</code> so it can be audited or retracted cleanly.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {!isDone ? (
            <Button variant="gold" busy={pushing} disabled={missing.length > 0} onClick={() => setAsking(true)} className="min-h-11 px-5">
              Push to the master graph
            </Button>
          ) : (
            <span className="rounded-full bg-[#ecfdf5] px-3.5 py-1.5 text-sm font-semibold text-[#059669]">
              ✓ Pushed to Neo4j
            </span>
          )}
        </div>
      </section>

      {missing.length > 0 && (
        <Notice kind="warning" title="Some nodes are not on the master graph">
          <p>
            These keyed nodes were not found on Neo4j: {missing.map(([k, n]) => `${k} (${formatInt(n)})`).join(", ")}.
            The push is disabled so no bare nodes are created by mistake.
          </p>
        </Notice>
      )}
      {pushing && <Notice kind="info">Sending enriched properties to the master graph...</Notice>}
      {failed && (
        <Notice kind="error" title="The push request failed">
          <p>{failed}</p>
          <p className="mt-1">Nothing is deleted on the master graph.</p>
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
        <Stat label="Nodes staged" value={formatInt(totalNodes)} hint={`Updated in place via merge keys`} />
        <Stat label="Target labels" value={formatInt(d.plan.length)} hint={Object.keys(d.label_keys).join(", ")} />
        <Stat label="Algorithms" value={formatInt(d.algorithms.length)} hint={`Prefix ${d.prefix}*`} />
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

        <Card title="Check it in Neo4j" tone="surface" description={isDone ? "This run is in Neo4j. Run these queries in Neo4j Browser or Aura Explore:" : "After you push, verify the enriched properties in Neo4j:"}>
          <div className="space-y-3">
            {d.check_queries.map((q) => <CheckQueryBlock key={q.name} item={q} />)}
          </div>
        </Card>
      </div>

      <ConfirmDialog open={asking} onCancel={() => setAsking(false)} onConfirm={confirmed}
        title="Push enriched properties to Neo4j?" confirmLabel="Confirm and push">
        <p className="font-semibold text-[#08223b]">{sentence}</p>
        <p className="text-[#526277]">
          Labels updated: {Object.entries(d.label_keys).map(([l, k]) => `${l} (${k})`).join(", ")}.
        </p>
        <ul className="list-disc space-y-1 pl-5 text-[#526277]">
          <li><strong className="text-[#08223b]">Nothing is deleted</strong> on the master graph. A push never deletes.</li>
          <li>Every enriched node is stamped with <code className="font-mono text-[#08223b]">{d.prefix}run_id = {d.run_id}</code>.</li>
          <li>One <code className="font-mono text-[#08223b]">EnrichmentRun</code> marker node is written last once all batches land.</li>
        </ul>
      </ConfirmDialog>
    </div>
  );
}

// ---- MAIN SCREEN --------------------------------------------------------------------------------------------
const runLabel = (r: EnrichRunSummary) =>
  `${r.run_id} · ${r.status} · ${formatInt(r.nodes)} nodes · ${r.prefix}* · ${r.finished_at ? formatWhen(r.finished_at) : formatWhen(r.created_at)}`;

export default function Enrichment() {
  const [params, setParams] = useSearchParams();
  const schema = useLoad(() => api.enrichSchema(), "enrich-schema");
  const runs = useLoad(() => api.enrichRuns(), "enrich-runs");
  const reloadRuns = runs.reload;

  const fromAddress = params.get("run");
  const given = fromAddress && RUN_ID.test(fromAddress) ? fromAddress : null;
  const runId = given ?? runs.data?.runs[0]?.run_id ?? null;

  const rawStep = params.get("step");
  const step = (rawStep === "slice" || rawStep === "run" || rawStep === "results" || rawStep === "review") ? rawStep : "slice";

  const goStep = useCallback((nextStep: "slice" | "run" | "results" | "review") => {
    setParams((p) => { const n = new URLSearchParams(p); n.set("step", nextStep); return n; });
  }, [setParams]);

  const chooseRun = (id: string) => setParams((p) => { const n = new URLSearchParams(p); n.set("run", id); return n; });

  // Sync valid runId to localStorage, or clear stale runId when no runs exist
  useEffect(() => {
    if (runId) {
      setEnrichRunId(runId);
      if (fromAddress !== runId && step !== "slice") {
        setParams((p) => { const n = new URLSearchParams(p); n.set("run", runId); return n; }, { replace: true });
      }
    } else if (runs.data && runs.data.runs.length === 0) {
      setEnrichRunId(null);
    }
  }, [runId, fromAddress, step, runs.data, setParams]);

  const [seen, setSeen] = useState<{ id: string; manifest: EnrichManifest } | null>(null);
  const [problem, setProblem] = useState<{ id: string; text: string } | null>(null);
  const [round, setRound] = useState(0);
  const setParamsRef = useRef(setParams);
  setParamsRef.current = setParams;

  useEffect(() => {
    if (!runId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const poll = async () => {
      try {
        const manifest = await api.enrichRun(runId);
        if (!live) return;
        setSeen({ id: runId, manifest });
        setProblem(null);
        if (IN_PROGRESS.includes(manifest.status)) timer = setTimeout(poll, POLL_MS);
      } catch (e) {
        if (!live) return;
        // If a stale ?run= in the URL or localStorage no longer exists (404), drop it cleanly instead of trapping the screen
        if (errorStatus(e) === 404) {
          setEnrichRunId(null);
          setParamsRef.current((p) => { const n = new URLSearchParams(p); n.delete("run"); return n; }, { replace: true });
          reloadRuns();
          return;
        }
        setProblem({ id: runId, text: errorMessage(e) });
      }
    };
    void poll();
    return () => { live = false; clearTimeout(timer); };
  }, [runId, round, reloadRuns]);

  // Reload the runs dropdown only when the active run transitions status (e.g. running -> done), never in a loop
  const listedFor = useRef<{ id: string; status: StepStatus } | null>(null);
  const seenStatus = seen && seen.id === runId ? seen.manifest.status : null;
  useEffect(() => {
    if (!runId || !seenStatus) return;
    const last = listedFor.current;
    listedFor.current = { id: runId, status: seenStatus };
    if (last && last.id === runId && last.status !== seenStatus) reloadRuns();
  }, [runId, seenStatus, reloadRuns]);

  const [starting, setStarting] = useState(false);
  const [startProblem, setStartProblem] = useState<string | null>(null);
  const start = async (cfg: {
    mode: EnrichSliceMode; query: string; text: string; searchLabel: string;
    k: number; hops: number; algorithms: EnrichAlgorithmId[]; prefix: string;
    weightProperty: string | null; embeddingDim: number;
  }) => {
    setStarting(true);
    setStartProblem(null);
    try {
      const { run_id } = await api.enrichStart({
        slice: {
          mode: cfg.mode,
          query: cfg.mode === "cypher" ? cfg.query : null,
          text: cfg.mode === "search" ? cfg.text : null,
          search_label: cfg.mode === "search" && cfg.searchLabel !== "All labels" ? cfg.searchLabel : null,
          k: cfg.k,
          hops: cfg.hops,
        },
        algorithms: cfg.algorithms,
        prefix: cfg.prefix,
        weight_property: cfg.weightProperty,
        embedding_dim: cfg.embeddingDim,
      });
      setEnrichRunId(run_id);
      reloadRuns();
      setParams((p) => { const n = new URLSearchParams(p); n.set("run", run_id); n.set("step", "run"); return n; });
      setRound((r) => r + 1);
    } catch (e) {
      setStartProblem(errorMessage(e));
    } finally {
      setStarting(false);
    }
  };

  const manifest = seen && seen.id === runId ? seen.manifest : null;
  const error = problem && problem.id === runId ? problem.text : null;
  const list = runs.data?.runs ?? [];
  const isDone = manifest?.status === "done";
  const pushed = Boolean(manifest?.steps.some((s) => s.name === "push" && s.status === "done"));

  if (step === "slice") {
    return (
      <>
        {startProblem && <div className="mb-4"><Notice kind="error" title="The enrichment run did not start">{startProblem}</Notice></div>}
        <EnrichmentSlice
          schema={schema.data}
          starting={starting}
          onStart={start}
        />
      </>
    );
  }

  if (step === "run") {
    const pullCounts = manifest?.steps.find((s) => s.name === "pull")?.counts ?? {};
    const enrichCounts = manifest?.steps.find((s) => s.name === "enrich")?.counts ?? {};
    const stageCounts = manifest?.steps.find((s) => s.name === "stage")?.counts ?? {};
    return (
      <Page
        title="Run & models"
        purpose="Pulled your subgraph into Relate, computed the selected GDS properties locally, and staged a dry run against Neo4j."
        actions={
          <>
            {isDone && <Button variant="primary" onClick={() => goStep("results")}>See the results &rarr;</Button>}
            {isDone && <Button onClick={() => goStep("review")}>Review and push</Button>}
          </>
        }
      >
        <div className="grid grid-cols-2 gap-3.5 lg:grid-cols-4">
          <div className="rounded-2xl border border-[#f0d49a] bg-[#fdf6e7] p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Subgraph pulled</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {pullCounts.nodes != null ? `${formatInt(pullCounts.nodes)} nodes` : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">
              {pullCounts.relationships != null ? `${formatInt(pullCounts.relationships)} relationships in Relate` : "Waiting for pull"}
            </p>
          </div>
          <div className="rounded-2xl border border-[#f0d49a] bg-[#fdf6e7] p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">GDS algorithms</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {manifest ? plural(manifest.algorithms.length, "algorithm") : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">
              {manifest
                ? `${manifest.algorithms.join(", ")}${manifest.weight_property ? ` · weighted by ${manifest.weight_property}` : ""}`
                : "NetworkX + PyG"}
            </p>
          </div>
          <div className="rounded-2xl border border-[#e2e8f0] bg-white p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Structure discovered</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {enrichCounts.communities != null ? plural(enrichCounts.communities, "community", "communities")
                : enrichCounts.components != null ? plural(enrichCounts.components, "component") : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">
              {enrichCounts.embedding_dim != null ? `${enrichCounts.embedding_dim}-dim Node2Vec vectors` : "Centrality & topology"}
            </p>
          </div>
          <div className="rounded-2xl border border-[#e2e8f0] bg-white p-4">
            <p className="font-display text-[15px] font-bold text-[#08223b]">Staged for push</p>
            <p className="mt-1.5 font-display text-2xl font-extrabold tabular-nums text-[#08223b]">
              {stageCounts.rows != null ? plural(stageCounts.rows, "node") : "-"}
            </p>
            <p className="mt-0.5 text-xs text-[#526277]">
              {manifest ? `Prefix ${manifest.prefix}*` : "Waiting for stage"}
            </p>
          </div>
        </div>

        <Card title="The run">
          {list.length === 0 && !runId ? (
            <div className="space-y-3">
              <Notice kind="info" title="No enrichment runs yet">Go to Slice to pick a Cypher or search subgraph and run GDS enrichment.</Notice>
              <Button variant="primary" onClick={() => goStep("slice")}>Go to Slice</Button>
            </div>
          ) : (
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-64 flex-1">
                <Field as="select" label="Run" value={runId ?? ""} onChange={(e) => chooseRun(e.target.value)}>
                  {runId && !list.some((r) => r.run_id === runId) && <option value={runId}>{runId}</option>}
                  {list.map((r) => <option key={r.run_id} value={r.run_id}>{runLabel(r)}</option>)}
                </Field>
              </div>
              <Button onClick={() => goStep("slice")}>New slice &rarr;</Button>
            </div>
          )}

          {runId && error && (
            <Notice kind="error" title="Could not load run status">
              <p>{error}</p>
              <div className="mt-3"><Button size="sm" onClick={() => setRound((r) => r + 1)}>Try again</Button></div>
            </Notice>
          )}
          {runId && !manifest && !error && <p role="status" className="text-sm text-[#526277]">Loading run {runId}...</p>}
          {manifest && (
            <>
              <p role="status" className="text-sm text-[#526277]">
                Run <code className="font-mono text-[#08223b]">{manifest.run_id}</code> ·{" "}
                {formatInt(manifest.steps.filter((s) => s.status === "done").length)} of {formatInt(manifest.steps.length)} steps done
              </p>
              <EnrichmentRunSteps manifest={manifest} />
            </>
          )}
        </Card>
      </Page>
    );
  }

  if (step === "results") {
    return (
      <Page
        title="Enrichment results"
        purpose="Inspect the enriched subgraph preview, Louvain communities, centrality rankings, and Node2Vec vectors before writing back."
        actions={runId ? <Button variant="primary" onClick={() => goStep("review")}>Review and push &rarr;</Button> : undefined}
      >
        {!runId ? (
          <Notice kind="info" title="No run selected">Run an enrichment from Slice first to inspect results.</Notice>
        ) : !isDone ? (
          <Notice kind="info" title="Run still in progress">Check Run &amp; models while the subgraph finishes computing.</Notice>
        ) : (
          <EnrichmentResultsView key={runId} runId={runId} onReview={() => goStep("review")} />
        )}
      </Page>
    );
  }

  return (
    <Page
      title="Review and push"
      purpose="Verify the dry-run plan and Neo4j check queries before writing enriched properties back to the master graph. Nothing is ever deleted."
    >
      {!runId ? (
        <Notice kind="info" title="No run selected">Start an enrichment run from Slice first to review its write-back.</Notice>
      ) : (
        <EnrichmentReviewView
          key={runId}
          runId={runId}
          pushedAlready={pushed}
          onPushed={() => { setRound((r) => r + 1); reloadRuns(); }}
        />
      )}
    </Page>
  );
}
