// The conversation map: one dot per conversation, drawn in SVG by hand. Colour says one thing only: the conversation
// ended in defeat (red) or it did not (grey). Dots that sit almost on the same spot are fanned out into a small disc
// (golden-angle spiral, defeat at the centre), so none hides another. Hover for a tooltip. A cluster picked in the tree
// keeps its dots at full strength and fades the rest.
import { useMemo, useState } from "react";
import type { NaMapPoint } from "../api/types";
import { DataTable, type DataColumn } from "./DataTable";
import { cx } from "./ui";

export const MAP_W = 800;
export const MAP_H = 480;
const PAD = 24;
const NEAR = 6; // dots closer than this (in drawing units) share a disc
const STEP = 4.4; // the spiral's spacing: a bit more than a dot's width
const RADIUS = 3.2;
const GOLDEN = 2.399963229728653; // radians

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

  // Defeat first, then by id: a disc is anchored on a defeat dot when it has one, and the order never depends on input order.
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

const RED = "#dc2626"; // red-600, the app's error red
const GREY = "#94a3b8"; // slate-400

/** "Went badly" is the screen's word for a defeat, defined here once, where red is first explained. */
export const WENT_BADLY =
  "Went badly: the customer asked for a person, or the agent handed off when the help desk's own rules did not require it.";

export function MapLegend() {
  return (
    <ul aria-label="Legend" className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-slate-700">
      <li className="flex items-start gap-2"><span aria-hidden="true" className="mt-1 inline-block h-3 w-3 shrink-0 rounded-full" style={{ background: RED }} />{WENT_BADLY}</li>
      <li className="flex items-start gap-2"><span aria-hidden="true" className="mt-1 inline-block h-3 w-3 shrink-0 rounded-full" style={{ background: GREY }} />Did not go badly</li>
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

export function NaMap({ points, selected }: {
  points: NaMapPoint[];
  /** The tree row picked, or null. Its conversations stay at full strength; the others fade. */
  selected: { cluster_key: string; level: number; label: number | null } | null;
}) {
  const placed = useMemo(() => layoutPoints(points), [points]);
  const [hover, setHover] = useState<PlacedPoint | null>(null);
  const on = (p: NaMapPoint) => selected === null || pointInCluster(p, selected);
  // Faded dots go first and defeat dots last, so red is never buried under grey.
  const drawn = useMemo(() => [...placed].sort((a, b) => Number(a.point.defeat) - Number(b.point.defeat)), [placed]);
  return (
    <div className="space-y-3">
      <div className="relative">
        <svg viewBox={`0 0 ${MAP_W} ${MAP_H}`} role="img" aria-label={`Map of ${points.length} conversations, each a dot; red dots went badly`}
          className="block w-full rounded-md border border-slate-200 bg-white" onMouseLeave={() => setHover(null)}>
          {drawn.map((d) => {
            const lit = on(d.point);
            return (
              <circle key={d.point.conversation_id} data-conversation={d.point.conversation_id} data-defeat={d.point.defeat}
                data-state={selected === null ? "all" : lit ? "highlighted" : "faded"}
                cx={d.x.toFixed(1)} cy={d.y.toFixed(1)} r={RADIUS} fill={d.point.defeat ? RED : GREY}
                opacity={lit ? 1 : 0.12} stroke="#fff" strokeWidth={0.6}
                onMouseEnter={() => setHover(d)} onMouseLeave={() => setHover((h) => (h === d ? null : h))} />
            );
          })}
        </svg>
        {hover && (
          <div role="tooltip" style={{ left: `${(hover.x / MAP_W) * 100}%`, top: `${(hover.y / MAP_H) * 100}%` }}
            className={cx("pointer-events-none absolute z-10 w-56 -translate-x-1/2 rounded-md border border-slate-200 bg-white p-2 text-xs shadow-md",
              hover.y > MAP_H / 2 ? "-translate-y-full -mt-3" : "mt-3")}>
            <p className="font-semibold text-slate-900">{hover.point.conversation_id}</p>
            <p className="text-slate-700">Customer said: {hover.point.issue}</p>
            <p className="text-slate-700">Ended: {outcomeText(hover.point.outcome)}</p>
            <p className="text-slate-700">Cluster: {hover.point.cluster < 0 ? "none" : hover.point.cluster}</p>
          </div>
        )}
      </div>
      <MapLegend />
      <details className="rounded-md border border-slate-200">
        <summary className="cursor-pointer px-4 py-2 text-sm font-medium text-slate-800 focus-visible:outline-2 focus-visible:outline-indigo-600">
          View as table
        </summary>
        <div className="border-t border-slate-200 p-3">
          <DataTable columns={TABLE_COLUMNS} rows={points} rowKey={(p) => p.conversation_id} caption="The conversations on the map"
            noun="conversations" initialSort={{ key: "defeat", dir: "desc" }} />
        </div>
      </details>
    </div>
  );
}
