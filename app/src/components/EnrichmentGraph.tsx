// Basic subgraph preview for General Enrichment on a midnight navy stage.
// Intentionally kept clean and simple (click-to-inspect + member dropdown), with a Bridgr upgrade ribbon.
import { useId, useMemo, useState } from "react";
import type { GraphEdge, GraphNode } from "../api/types";
import { BridgrRibbon } from "./BridgrRibbon";
import { layoutGraph, type Point } from "./graphLayout";

const W = 720;
const H = 430;

// High-contrast categorical palette on midnight navy for Louvain communities
const COMM_COLORS = [
  "#e8a317", "#38bdf8", "#34d399", "#fb7185", "#a78bfa", "#fb923c", "#2dd4bf", "#f472b6",
];

function numProp(n: GraphNode, key: string): number | null {
  const v = n.props[key];
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function displayKey(n: GraphNode): string {
  const v = n.props.display_key;
  return typeof v === "string" && v ? v : n.id;
}

function nodeColor(n: GraphNode): string {
  const comm = numProp(n, "community");
  if (comm !== null) return COMM_COLORS[Math.abs(Math.round(comm)) % COMM_COLORS.length];
  let hash = 0;
  for (let i = 0; i < n.label.length; i++) hash = (hash * 31 + n.label.charCodeAt(i)) >>> 0;
  return COMM_COLORS[hash % COMM_COLORS.length];
}

export function EnrichmentGraph({
  nodes,
  edges,
  totalNodes,
  name = "Enriched subgraph",
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  totalNodes?: number;
  name?: string;
}) {
  const uid = useId().replace(/[^A-Za-z0-9]/g, "_");
  const arrowId = `enr-arrow-${uid}`;
  const arrowHiId = `enr-arrow-hi-${uid}`;
  const selectId = `enr-select-${uid}`;
  const [selected, setSelected] = useState<string | null>(null);

  const byId = useMemo(() => new Map(nodes.map((n) => [n.id, n] as const)), [nodes]);
  const links = useMemo(() => edges.filter((e) => byId.has(e.source) && byId.has(e.target)), [edges, byId]);
  const points = useMemo(() => layoutGraph(nodes, links, { width: W, height: H, padding: 54 }), [nodes, links]);

  const maxPr = useMemo(
    () => Math.max(0.0001, ...nodes.map((n) => numProp(n, "pagerank") ?? 0)),
    [nodes],
  );

  if (nodes.length === 0) {
    return <p className="text-sm text-[#526277]">No nodes to preview in this subgraph.</p>;
  }

  const sel = selected ? byId.get(selected) ?? null : null;
  const radiusOf = (n: GraphNode) => {
    const pr = numProp(n, "pagerank");
    if (pr === null) return 10;
    return 8 + Math.round((pr / maxPr) * 8);
  };

  const lineCoords = (e: GraphEdge, a: Point, b: Point) => {
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1;
    const targetNode = byId.get(e.target);
    const pad = (targetNode ? radiusOf(targetNode) : 10) + 4;
    return { x1: a.x, y1: a.y, x2: b.x - (dx / d) * pad, y2: b.y - (dy / d) * pad };
  };

  const selNeighbors = sel
    ? links.filter((e) => e.source === sel.id || e.target === sel.id).slice(0, 6)
    : [];

  return (
    <figure className="space-y-3">
      <div className="ring-stage-dark overflow-hidden rounded-2xl text-slate-100 shadow-lg">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-400/20 px-4 py-3 text-sm">
          <strong className="font-display font-bold text-white">Subgraph preview</strong>
          <span className="text-xs text-slate-400">
            Showing {nodes.length}{totalNodes && totalNodes > nodes.length ? ` of ${totalNodes}` : ""} nodes · {links.length} links
          </span>
        </div>

        <svg
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label={`${name}: ${nodes.length} nodes and ${links.length} links`}
          className="block h-auto w-full"
        >
          <defs>
            <marker id={arrowId} viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 1 L10 5 L0 9 z" fill="#7c98ba" />
            </marker>
            <marker id={arrowHiId} viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
              <path d="M0 1 L10 5 L0 9 z" fill="#ffd36a" />
            </marker>
          </defs>

          {links.map((e, i) => {
            const on = sel !== null && (e.source === sel.id || e.target === sel.id);
            const dim = sel !== null && !on;
            return (
              <line
                key={`${e.source}>${e.target}>${i}`}
                {...lineCoords(e, points.get(e.source)!, points.get(e.target)!)}
                stroke={on ? "#ffd36a" : "#7c98ba"}
                strokeWidth={on ? 2.2 : 1.15}
                opacity={dim ? 0.18 : on ? 0.95 : 0.55}
                strokeLinecap="round"
                markerEnd={`url(#${on ? arrowHiId : arrowId})`}
              />
            );
          })}

          {nodes.map((n) => {
            const p = points.get(n.id)!;
            const r = radiusOf(n);
            const on = sel?.id === n.id;
            const linked = sel !== null && links.some((e) => (e.source === sel.id && e.target === n.id) || (e.target === sel.id && e.source === n.id));
            const dim = sel !== null && !on && !linked;
            const color = nodeColor(n);
            const showText = nodes.length <= 28 || on || linked;
            return (
              <g
                key={n.id}
                transform={`translate(${p.x.toFixed(1)},${p.y.toFixed(1)})`}
                onClick={() => setSelected((cur) => (cur === n.id ? null : n.id))}
                opacity={dim ? 0.28 : 1}
                className="cursor-pointer"
              >
                <title>{`${n.label} ${displayKey(n)}`}</title>
                <circle
                  r={r}
                  fill={color}
                  stroke={on ? "#ffffff" : "#0b1826"}
                  strokeWidth={on ? 3 : 1.6}
                />
                {showText && (
                  <text
                    y={r + 13}
                    textAnchor="middle"
                    className="fill-slate-100 font-mono text-[10px] font-semibold"
                    stroke="#0b1826"
                    strokeWidth="3.5"
                    paintOrder="stroke"
                  >
                    {displayKey(n).slice(0, 14)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>

        <div className="mx-4 mb-3.5 rounded-xl border border-[#e8a317]/30 bg-[#122945]/90 px-4 py-3 text-[13px]" aria-live="polite">
          {sel ? (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-[#ffd36a]">
                  <span className="font-mono">{displayKey(sel)}</span>
                  <span className="ml-2 font-normal text-slate-300">:{sel.label}</span>
                  {typeof sel.props.props_preview === "string" && sel.props.props_preview && (
                    <span className="ml-2 font-normal text-xs text-slate-300">({sel.props.props_preview})</span>
                  )}
                </p>
                <button
                  type="button"
                  onClick={() => setSelected(null)}
                  className="rounded-md border border-white/20 bg-white/10 px-2 py-0.5 text-xs font-semibold text-white hover:bg-white/20"
                >
                  Clear
                </button>
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-200 tabular-nums">
                {numProp(sel, "pagerank") !== null && <span>PageRank <strong>{numProp(sel, "pagerank")!.toFixed(4)}</strong></span>}
                {numProp(sel, "community") !== null && <span>Community <strong>#{numProp(sel, "community")}</strong></span>}
                {numProp(sel, "betweenness") !== null && <span>Betweenness <strong>{numProp(sel, "betweenness")!.toFixed(4)}</strong></span>}
                {numProp(sel, "component") !== null && <span>Component <strong>#{numProp(sel, "component")}</strong></span>}
                {numProp(sel, "degree") !== null && <span>Degree <strong>{numProp(sel, "degree")}</strong></span>}
                {numProp(sel, "triangles") !== null && <span>Triangles <strong>{numProp(sel, "triangles")}</strong></span>}
              </div>
              {selNeighbors.length > 0 && (
                <p className="text-xs text-slate-300">
                  Links:{" "}
                  {selNeighbors.map((e, idx) => {
                    const other = byId.get(e.source === sel.id ? e.target : e.source);
                    return (
                      <span key={idx}>
                        {idx > 0 ? ", " : ""}
                        <span className="font-mono text-slate-100">{other ? displayKey(other) : "?"}</span> ({e.type})
                      </span>
                    );
                  })}
                </p>
              )}
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
              <span>Nodes are colored by Louvain community and sized by PageRank.</span>
              <span className="text-slate-400">Click any node to inspect</span>
            </div>
          )}
        </div>

        <BridgrRibbon theme="dark" />
      </div>

      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label htmlFor={selectId} className="font-semibold text-[#08223b]">Node to inspect</label>
        <select
          id={selectId}
          value={selected ?? ""}
          onChange={(e) => setSelected(e.target.value || null)}
          className="rounded-lg border border-[#cbd5e1] bg-white px-3 py-1.5 text-sm text-[#0b1826]"
        >
          <option value="">None</option>
          {nodes.map((n) => (
            <option key={n.id} value={n.id}>
              {displayKey(n)} ({n.label})
            </option>
          ))}
        </select>
      </div>
    </figure>
  );
}
