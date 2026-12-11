// The cluster tree: root (all conversations), headline clusters, and finer subclusters, worst defeat rate first.
import { useMemo, useState } from "react";
import type { NaTreeNode } from "../api/types";
import { formatInt } from "./format";
import { cx } from "./ui";

export const nodeName = (n: NaTreeNode) => (n.level === 0 ? "All conversations" : n.name);
const percent = (f: number) => `${Math.round(f * 100)}%`;
const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]";

/** Children of each node, worst defeat rate first (ties by size, then key, so the order is stable). */
export function childrenOf(nodes: NaTreeNode[]): Map<string | null, NaTreeNode[]> {
  const by = new Map<string | null, NaTreeNode[]>();
  for (const n of nodes) by.set(n.parent_key, [...(by.get(n.parent_key) ?? []), n]);
  for (const list of by.values()) {
    list.sort((a, b) => b.defeat_rate - a.defeat_rate || b.size - a.size || (a.cluster_key < b.cluster_key ? -1 : 1));
  }
  return by;
}

function Row({ node, kids, depth, selected, onSelect, open, toggle }: {
  node: NaTreeNode; kids: Map<string | null, NaTreeNode[]>; depth: number; selected: string | null;
  onSelect: (n: NaTreeNode | null) => void; open: Set<string>; toggle: (key: string) => void;
}) {
  const children = kids.get(node.cluster_key) ?? [];
  const isOpen = open.has(node.cluster_key);
  const name = nodeName(node);
  const picked = selected === node.cluster_key;
  const pct = Math.round(node.defeat_rate * 100);
  const lowRisk = pct < 20;

  return (
    <li data-cluster={node.cluster_key} data-level={node.level} className="border-b border-[#e2e8f0] last:border-b-0">
      <div
        className={cx(
          "px-3 py-3 transition-[background-color] duration-150",
          picked ? "bg-[#fdf6e7] shadow-[inset_3px_0_0_#e8a317]" : "hover:bg-[#f5f7fa]",
          depth >= 2 && !picked && "bg-[#fafbfd]",
        )}
        style={{ paddingLeft: `${depth * 1 + 0.75}rem` }}
      >
        <div className="flex items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5">
            <button type="button" aria-label={`${isOpen ? "Collapse" : "Expand"} ${name}`} aria-expanded={isOpen}
              onClick={() => toggle(node.cluster_key)}
              className={cx("w-5 shrink-0 rounded text-xs text-[#526277] hover:text-[#08223b]", FOCUS)}>
              <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span>
            </button>
            <button type="button" aria-pressed={picked} onClick={() => onSelect(picked ? null : node)}
              className={cx("truncate rounded text-left font-display text-[15px] font-bold text-[#08223b] hover:underline", FOCUS)}>
              {name}
            </button>
          </div>
          <span className={cx("shrink-0 text-[13px] font-bold tabular-nums", lowRisk ? "text-[#059669]" : "text-[#dc2626]")}
            aria-label={`Went badly ${percent(node.defeat_rate)}`}>
            {percent(node.defeat_rate)} went badly
          </span>
        </div>

        <div aria-hidden="true" className="mt-1.5 ml-6 h-1.5 overflow-hidden rounded-full bg-[#e2e8f0]">
          <div className={cx("h-full rounded-full transition-[width] duration-200", lowRisk ? "bg-[#059669]" : "bg-[#dc2626]")}
            style={{ width: `${pct}%` }} />
        </div>

        <div className="mt-1.5 ml-6 flex items-baseline justify-between gap-2 text-[13px] text-[#526277]">
          <span className="min-w-0 truncate">{node.top_issue}</span>
          <span className="shrink-0 tabular-nums">{formatInt(node.size)} conversations</span>
        </div>
      </div>

      {isOpen && (
        <div>
          {node.summary && (
            <p className="bg-[#f8fafc] px-4 py-2 text-xs text-[#526277]" style={{ paddingLeft: `${depth * 1 + 2.25}rem` }}>
              {node.summary}
            </p>
          )}
          {children.length > 0 && (
            <ul className="border-t border-[#e2e8f0]">
              {children.map((c) => <Row key={c.cluster_key} node={c} kids={kids} depth={depth + 1} selected={selected}
                onSelect={onSelect} open={open} toggle={toggle} />)}
            </ul>
          )}
        </div>
      )}
    </li>
  );
}

export function NaTree({ nodes, selected, onSelect }: {
  nodes: NaTreeNode[]; selected: string | null; onSelect: (n: NaTreeNode | null) => void;
}) {
  const kids = useMemo(() => childrenOf(nodes), [nodes]);
  const roots = kids.get(null) ?? [];
  const [open, setOpen] = useState<Set<string>>(() => new Set(roots.map((r) => r.cluster_key)));
  const toggle = (key: string) => setOpen((o) => { const next = new Set(o); if (!next.delete(key)) next.add(key); return next; });
  return (
    <div className="space-y-2.5">
      <div className="overflow-hidden rounded-2xl border border-[#e2e8f0] bg-white">
        <ul aria-label="Cluster tree">
          {roots.map((r) => <Row key={r.cluster_key} node={r} kids={kids} depth={0} selected={selected} onSelect={onSelect}
            open={open} toggle={toggle} />)}
        </ul>
      </div>
      <p className="text-xs text-[#526277]">Pick a cluster to spotlight its conversations on the map. Pick it again to clear.</p>
    </div>
  );
}
