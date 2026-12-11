// The conversation map: one dot per conversation, drawn cleanly in SVG. Red dots went badly, slate dots did not.
// Deliberately kept crisp and straightforward inside subgraph-lab, with a Bridgr ribbon inviting full visual exploration.
import { useMemo, useState } from "react";
import type { NaMapPoint } from "../api/types";
import { BridgrRibbon } from "./BridgrRibbon";
import { DataTable, type DataColumn } from "./DataTable";
import { cx } from "./ui";

export const MAP_W = 800;
export const MAP_H = 480;
const PAD = 32;
const NEAR = 6;
const STEP = 4.4;
const RADIUS = 3.6;
const GOLDEN = 2.399963229728653;

export const OUTCOME_TEXT: Record<string, string> = {
  resolved: "Resolved", handed_off: "Handed off", asked_for_person: "Asked for a person", abandoned: "Left",
};
export const outcomeText = (o: string) => OUTCOME_TEXT[o] ?? o;

export interface PlacedPoint { point: NaMapPoint; x: number; y: number }

/** Where each dot is drawn. Pure and deterministic: the same points always give the same picture. */
export function layoutPoints(points: NaMapPoint[]): PlacedPoint[] {
  if (points.length === 0) return [];
  const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
  const scale = Math.min((MAP_W - 2 * PAD) / Math.max(1e-9, maxX - minX), (MAP_H - 2 * PAD) / Math.max(1e-9, maxY - minY));
  const offX = (MAP_W - (maxX - minX) * scale) / 2, offY = (MAP_H - (maxY - minY) * scale) / 2;
  const base = points.map((p) => ({ point: p, x: offX + (p.x - minX) * scale, y: MAP_H - (offY + (p.y - minY) * scale) }));

  const order = [...base].sort((a, b) =>
    Number(b.point.defeat) - Number(a.point.defeat) || (a.point.conversation_id < b.point.conversation_id ? -1 : 1));
  const taken = new Set<PlacedPoint>();
  const out = new Map<PlacedPoint, PlacedPoint>();
  for (const anchor of order) {
    if (taken.has(anchor)) continue;
    const group = order.filter((q) => !taken.has(q) && Math.hypot(q.x - anchor.x, q.y - anchor.y) <= NEAR);
    group.forEach((q, i) => {
      taken.add(q);
      const r = STEP * Math.sqrt(i), a = i * GOLDEN;
      out.set(q, { point: q.point, x: anchor.x + r * Math.cos(a), y: anchor.y + r * Math.sin(a) });
    });
  }
  return base.map((b) => out.get(b)!);
}

/** The dots that belong to a tree row: a finer cluster by its key, a headline cluster by its key or label, the root all. */
export function pointInCluster(p: NaMapPoint, node: { cluster_key: string; level: number; label: number | null }): boolean {
  if (node.level === 0) return true;
  if (node.level === 2) return p.fine_cluster_key === node.cluster_key;
  return p.cluster_key === node.cluster_key || (node.label !== null && p.cluster === node.label);
}

const RED = "#dc2626";
const GREY = "#94a3b8";

export const WENT_BADLY =
  "Went badly: the customer asked for a person, or the agent handed off when the help desk's own rules did not require it.";

export function MapLegend() {
  return (
    <ul aria-label="Legend" className="flex flex-wrap gap-x-5 gap-y-1.5 text-[13px] text-[#526277]">
      <li className="flex items-start gap-2">
        <span aria-hidden="true" className="mt-1 inline-block h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: RED }} />
        <span><strong className="text-[#0b1826]">Went badly</strong>: {WENT_BADLY.replace(/^Went badly:\s*/i, "")}</span>
      </li>
      <li className="flex items-start gap-2">
        <span aria-hidden="true" className="mt-1 inline-block h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: GREY }} />
        <span>Did not go badly</span>
      </li>
    </ul>
  );
}

const TABLE_COLUMNS: DataColumn<NaMapPoint>[] = [
  { key: "conversation_id", header: "Conversation", sortValue: (p) => p.conversation_id },
  { key: "issue", header: "Customer said", sortValue: (p) => p.issue },
  { key: "outcome", header: "Ended", render: (p) => outcomeText(p.outcome), sortValue: (p) => p.outcome },
  { key: "defeat", header: "Went badly", render: (p) => (p.defeat ? "Yes" : "No"), sortValue: (p) => Number(p.defeat), firstSort: "desc" },
  { key: "cluster", header: "Cluster", render: (p) => (p.cluster < 0 ? "None" : String(p.cluster)), align: "right", sortValue: (p) => p.cluster },
  { key: "split", header: "Set", sortValue: (p) => p.split },
  { key: "turns", header: "Turns", align: "right", sortValue: (p) => p.turns },
  { key: "quality", header: "Quality", align: "right", render: (p) => String(Math.round(p.quality)), sortValue: (p) => p.quality },
];

export function NaMap({ points, selected, onClear, onOpenConversation }: {
  points: NaMapPoint[];
  selected: { cluster_key: string; level: number; label: number | null; name?: string; size?: number; defeat_rate?: number } | null;
  onClear?: () => void;
  onOpenConversation?: (id: string) => void;
}) {
  const placed = useMemo(() => layoutPoints(points), [points]);
  const [hover, setHover] = useState<PlacedPoint | null>(null);
  const on = (p: NaMapPoint) => selected === null || pointInCluster(p, selected);
  const drawn = useMemo(() => [...placed].sort((a, b) => Number(a.point.defeat) - Number(b.point.defeat)), [placed]);

  // Snug dashed highlight halos around each spatial island of a selected non-root cluster
  const halos = useMemo(() => {
    if (!selected || selected.level === 0) return [];
    const members = placed.filter((d) => pointInCluster(d.point, selected));
    if (members.length === 0) return [];
    const groups: PlacedPoint[][] = [];
    for (const m of members) {
      const hit = groups.find((g) => g.some((p) => Math.hypot(p.x - m.x, p.y - m.y) < 75));
      if (hit) hit.push(m);
      else groups.push([m]);
    }
    return groups.map((g) => {
      const xs = g.map((m) => m.x), ys = g.map((m) => m.y);
      const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
      return {
        cx: (minX + maxX) / 2,
        cy: (minY + maxY) / 2,
        rx: Math.max(22, (maxX - minX) / 2 + 14),
        ry: Math.max(20, (maxY - minY) / 2 + 14),
      };
    }).filter((h) => h.rx <= 115 && h.ry <= 105);
  }, [placed, selected]);

  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-2xl border border-[#e2e8f0] bg-[#f8fafc]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#e2e8f0] bg-white px-4 py-3 text-sm">
          <strong className="font-display font-bold text-[#08223b]">
            {selected && selected.level > 0 && selected.name
              ? `${selected.name}${selected.size !== undefined ? `: ${selected.size} conversations` : ""}${selected.defeat_rate !== undefined ? ` (${Math.round(selected.defeat_rate * 100)}% went badly)` : ""}`
              : `All ${points.length.toLocaleString()} conversations`}
          </strong>
          {selected && selected.level > 0 && onClear ? (
            <button type="button" onClick={onClear}
              className="rounded-lg border border-[#cbd5e1] bg-white px-2.5 py-1 text-xs font-semibold text-[#08223b] hover:bg-[#f5f7fa]">
              Clear highlight
            </button>
          ) : (
            <span className="text-xs text-[#526277]">Pick a cluster on the right or click a dot</span>
          )}
        </div>

        <div className="relative">
          <svg viewBox={`0 0 ${MAP_W} ${MAP_H}`} role="img"
            aria-label={`Map of ${points.length} conversations, each a dot; red dots went badly`}
            className="block w-full bg-[#f8fafc]" onMouseLeave={() => setHover(null)}>
            {halos.map((h, i) => (
              <ellipse key={i} cx={h.cx} cy={h.cy} rx={h.rx} ry={h.ry}
                fill="rgba(232,163,23,0.14)" stroke="#e8a317" strokeWidth="1.6" strokeDasharray="5 4" />
            ))}
            {drawn.map((d) => {
              const lit = on(d.point);
              return (
                <circle key={d.point.conversation_id} data-conversation={d.point.conversation_id} data-defeat={d.point.defeat}
                  data-state={selected === null ? "all" : lit ? "highlighted" : "faded"}
                  cx={d.x.toFixed(1)} cy={d.y.toFixed(1)} r={RADIUS} fill={d.point.defeat ? RED : GREY}
                  opacity={lit ? 0.95 : 0.12} stroke="#fff" strokeWidth={0.7}
                  style={{ cursor: onOpenConversation ? "pointer" : "default" }}
                  onClick={() => onOpenConversation?.(d.point.conversation_id)}
                  onMouseEnter={() => setHover(d)} onMouseLeave={() => setHover((h) => (h === d ? null : h))} />
              );
            })}
          </svg>
          {hover && (
            <div role="tooltip" style={{ left: `${(hover.x / MAP_W) * 100}%`, top: `${(hover.y / MAP_H) * 100}%` }}
              className={cx("pointer-events-none absolute z-10 w-56 -translate-x-1/2 rounded-xl bg-[#08223b] p-2.5 text-xs text-white shadow-xl",
                hover.y > MAP_H / 2 ? "-translate-y-full -mt-3" : "mt-3")}>
              <p className="font-mono font-semibold text-[#ffd36a]">{hover.point.conversation_id}</p>
              <p className="mt-0.5 text-slate-200">Customer said: {hover.point.issue}</p>
              <p className="text-slate-200">Ended: {outcomeText(hover.point.outcome)}</p>
              <p className="text-slate-300">Cluster: {hover.point.cluster < 0 ? "none" : hover.point.cluster}</p>
            </div>
          )}
        </div>

        <div className="border-t border-[#e2e8f0] bg-white px-4 py-3">
          <MapLegend />
        </div>
        <BridgrRibbon theme="light" />
      </div>

      <details className="rounded-xl border border-[#e2e8f0] bg-white">
        <summary className="cursor-pointer px-4 py-2.5 text-sm font-semibold text-[#08223b] focus-visible:outline-2 focus-visible:outline-[#08223b]">
          View as table
        </summary>
        <div className="border-t border-[#e2e8f0] p-3">
          <DataTable columns={TABLE_COLUMNS} rows={points} rowKey={(p) => p.conversation_id} caption="The conversations on the map"
            noun="conversations" initialSort={{ key: "defeat", dir: "desc" }} />
        </div>
      </details>
    </div>
  );
}
