// A community's members and the links between them, drawn cleanly as SVG on a midnight navy stage.
// Deliberately kept crisp and basic inside subgraph-lab, with a Bridgr ribbon inviting full visual graph analytics.
import { useId, useMemo, useState } from "react";
import type { GraphEdge, GraphNode } from "../api/types";
import { BridgrRibbon } from "./BridgrRibbon";
import { layoutGraph, type Point } from "./graphLayout";
import { formatAmount, formatScore } from "./score";

export const GRAPH_CAP = 300;
const W = 720;
const H = 430;

const isIdentifier = (n: GraphNode) => typeof n.props.kind === "string";
const scoreOf = (n: GraphNode): number | null => (typeof n.props.risk_score === "number" ? n.props.risk_score : null);

function pick(nodes: GraphNode[], cap: number): GraphNode[] {
  if (nodes.length <= cap) return nodes;
  const identifiers = nodes.filter(isIdentifier).slice(0, Math.floor(cap * 0.2));
  const accounts = nodes.filter((n) => !isIdentifier(n))
    .sort((a, b) => (scoreOf(b) ?? -1) - (scoreOf(a) ?? -1))
    .slice(0, cap - identifiers.length);
  return [...accounts, ...identifiers];
}

// Crimson risk ramp on midnight navy: slate-blue for low score to vivid crimson for high risk
const FROM = [100, 116, 139];
const TO = [185, 28, 28];
function fill(score: number | null): string {
  if (score === null) return "#334155";
  const t = Math.min(1, Math.max(0, score));
  return `rgb(${FROM.map((c, i) => Math.round(c + (TO[i] - c) * t)).join(",")})`;
}

const label = (n: GraphNode) => (isIdentifier(n) ? `${String(n.props.kind)} ${String(n.props.key ?? n.id)}` : n.id);
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const pairKey = (from: string, to: string) => `${from}>${to}`;

export function CommunityGraph({ nodes, edges, cap = GRAPH_CAP, memberCount, name = "Community graph" }: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  cap?: number;
  memberCount?: number;
  name?: string;
}) {
  const uid = useId().replace(/[^A-Za-z0-9]/g, "_");
  const markerCool = `arrow-cool-${uid}`;
  const markerHot = `arrow-hot-${uid}`;
  const selectId = `member-select-${uid}`;
  const [selected, setSelected] = useState<string | null>(null);

  const shown = useMemo(() => pick(nodes, cap), [nodes, cap]);
  const byId = useMemo(() => new Map(shown.map((n) => [n.id, n] as const)), [shown]);
  const links = useMemo(() => edges.filter((e) => byId.has(e.source) && byId.has(e.target)), [edges, byId]);
  const points = useMemo(() => layoutGraph(shown, links, { width: W, height: H, padding: 54 }), [shown, links]);

  if (nodes.length === 0) {
    return <p className="text-sm text-[#526277]">The lab drew no members for this community.</p>;
  }

  const accountsDrawn = shown.filter((n) => !isIdentifier(n)).length;
  const identifiersDrawn = shown.length - accountsDrawn;
  const isPayment = (e: GraphEdge) => !isIdentifier(byId.get(e.target)!);
  const payments = links.filter(isPayment);
  const maxAmount = Math.max(1, ...payments.map((e) => (typeof e.props.amount === "number" ? e.props.amount : 0)));
  const paid = new Set(payments.map((e) => pairKey(e.source, e.target)));
  const r = shown.length <= 20 ? 15 : shown.length <= 60 ? 10 : shown.length <= 150 ? 6.5 : 4.5;
  const withLabels = shown.length <= 40;
  const sel = selected ? byId.get(selected) ?? null : null;
  const left = nodes.length - shown.length;
  const unseen = memberCount !== undefined ? memberCount - accountsDrawn : 0;

  const line = (e: GraphEdge, p: Point, q: Point, arrow: boolean) => {
    const dx = q.x - p.x, dy = q.y - p.y;
    const len = Math.hypot(dx, dy) || 1;
    const ux = dx / len, uy = dy / len;
    const side = paid.has(pairKey(e.target, e.source)) ? 4 : 0;
    const ox = -uy * side, oy = ux * side;
    const at = r + 2, end = arrow ? r + 6 : r + 2;
    return { x1: p.x + ux * at + ox, y1: p.y + uy * at + oy, x2: q.x - ux * end + ox, y2: q.y - uy * end + oy };
  };

  const incident = sel ? links.filter((e) => e.source === sel.id || e.target === sel.id) : [];
  const facts: string[] = [];
  if (sel) {
    if (isIdentifier(sel)) {
      const members = incident.map((e) => e.source);
      facts.push(`Shared by ${plural(members.length, "account")}: ${members.join(", ")}.`);
    } else {
      for (const e of incident) {
        const other = e.source === sel.id ? e.target : e.source;
        const o = byId.get(other)!;
        if (isIdentifier(o)) {
          const sharing = links.filter((x) => x.target === other).length - 1;
          facts.push(`Shares ${label(o)} with ${plural(sharing, "other account")}.`);
        } else {
          const n = typeof e.props.payments === "number" ? e.props.payments : null;
          const amount = typeof e.props.amount === "number" ? `, ${formatAmount(e.props.amount)} in all` : "";
          const count = n === null ? "Payments" : plural(n, "payment");
          facts.push(e.source === sel.id ? `${count} to ${other}${amount}.` : `${count} from ${other}${amount}.`);
        }
      }
    }
  }

  return (
    <figure className="space-y-3">
      <div className="ring-stage-dark overflow-hidden rounded-2xl text-slate-100 shadow-lg">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-400/20 px-4 py-3 text-sm">
          <strong className="font-display font-bold text-white">Members and links</strong>
          <span className="text-xs text-slate-400">
            {plural(accountsDrawn, "account")} · {plural(identifiersDrawn, "shared identifier")} · {plural(payments.length, "payment link")}
          </span>
        </div>

        <svg viewBox={`0 0 ${W} ${H}`} role="img"
          aria-label={`${name}: ${plural(accountsDrawn, "account")}, ${plural(identifiersDrawn, "shared identifier")} and ${plural(payments.length, "payment link")}`}
          className="block h-auto w-full">
          <defs>
            <marker id={markerCool} viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
              <path d="M0 1 L10 5 L0 9 z" fill="#8da9cc" />
            </marker>
            <marker id={markerHot} viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
              <path d="M0 1 L10 5 L0 9 z" fill="#f87171" />
            </marker>
          </defs>
          {links.map((e, i) => {
            const pay = isPayment(e);
            const amount = typeof e.props.amount === "number" ? e.props.amount : 0;
            const on = sel !== null && (e.source === sel.id || e.target === sel.id);
            const dim = sel !== null && !isIdentifier(sel) && !on;
            return (
              <line key={`${e.source}>${e.target}>${i}`} {...line(e, points.get(e.source)!, points.get(e.target)!, pay)}
                stroke={pay ? (on ? "#f87171" : "#8da9cc") : (on || !sel ? "#e8a317" : "#475569")}
                strokeWidth={pay ? (on ? 2.6 : 1.3 + 2 * (amount / maxAmount)) : (on ? 2 : 1.3)}
                strokeDasharray={pay ? undefined : "4 4"}
                opacity={dim ? 0.25 : pay ? 0.88 : (on ? 0.95 : 0.58)}
                strokeLinecap="round"
                markerEnd={pay ? `url(#${on ? markerHot : markerCool})` : undefined}
                className={pay && on ? "flow-edge" : undefined} />
            );
          })}
          {shown.map((n) => {
            const p = points.get(n.id)!;
            const ident = isIdentifier(n);
            const on = sel?.id === n.id;
            const s = scoreOf(n);
            return (
              <g key={n.id} transform={`translate(${p.x} ${p.y})`} onClick={() => setSelected(on ? null : n.id)} className="cursor-pointer">
                <title>{ident ? label(n) : s === null ? n.id : `${n.id}, risk score ${formatScore(s)}`}</title>
                {ident ? (
                  <rect x={-r} y={-r} width={2 * r} height={2 * r} rx={6} fill="#e8a317"
                    stroke={on ? "#ffffff" : "#0b1826"} strokeWidth={on ? 3 : 1.8} />
                ) : (
                  <circle r={on ? r + 2 : r} fill={on ? "#ef4444" : fill(s)}
                    stroke={on ? "#ffd36a" : "#f8fafc"} strokeWidth={on ? 3 : 1.6} />
                )}
                {withLabels && (
                  <text y={r + 14} textAnchor="middle" fontSize="10.5" fontFamily="JetBrains Mono, monospace" fontWeight="600"
                    fill={ident ? "#ffd36a" : "#f8fafc"} stroke="#0b1826" strokeWidth="3.5" paintOrder="stroke">
                    {ident ? String(n.props.key ?? n.id) : n.id}
                  </text>
                )}
              </g>
            );
          })}
        </svg>

        {/* Basic inline node inspector */}
        <div aria-live="polite" className="mx-4 mb-3.5 rounded-xl border border-[#e8a317]/30 bg-[#122945]/90 px-4 py-3 text-[13px]">
          {sel ? (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold text-[#ffd36a]">
                  {label(sel)}
                  {!isIdentifier(sel) && scoreOf(sel) !== null && (
                    <span className="font-normal text-slate-300">, risk score {formatScore(scoreOf(sel)!)}</span>
                  )}
                </p>
                <button type="button" onClick={() => setSelected(null)}
                  className="rounded-md border border-white/20 bg-white/10 px-2 py-0.5 text-xs font-semibold text-white hover:bg-white/20">
                  Show all
                </button>
              </div>
              {facts.length > 0 ? (
                <ul className="list-disc space-y-0.5 pl-4 text-xs text-slate-200">
                  {facts.map((f, i) => <li key={i}>{f}</li>)}
                </ul>
              ) : <p className="text-xs text-slate-300">Nothing else in this picture links to it.</p>}
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-slate-200">
                <strong className="text-[#ffd36a]">Circles</strong> are accounts, <strong className="text-[#ffd36a]">gold squares</strong> are shared identifiers, arrows are payments.
              </span>
              <span className="text-xs text-slate-400">Click any node to inspect</span>
            </div>
          )}
        </div>

        <BridgrRibbon theme="dark" />
      </div>

      {(left > 0 || unseen > 0) && (
        <p role="note" className="text-sm font-semibold text-[#8a5b08]">
          {left > 0 && <>Drawing {shown.length} of the {nodes.length} nodes the lab sent, the highest-scoring accounts first. </>}
          {unseen > 0 && <>{accountsDrawn} of the community&apos;s {memberCount} members are drawn.</>}
        </p>
      )}

      {/* Keyboard-accessible member selector */}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label htmlFor={selectId} className="font-semibold text-[#08223b]">Member to inspect</label>
        <select id={selectId} value={sel ? sel.id : ""} onChange={(e) => setSelected(e.target.value || null)}
          className="rounded-lg border border-[#cbd5e1] bg-white px-3 py-1.5 text-sm text-[#0b1826]">
          <option value="">None</option>
          {shown.map((n) => <option key={n.id} value={n.id}>{label(n)}</option>)}
        </select>
      </div>
    </figure>
  );
}
