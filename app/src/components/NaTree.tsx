// The cluster tree: the root (all conversations), the headline clusters, and the finer clusters inside them, as an
// indented list. Worst defeat rate first within a level. Each row shows size, defeat rate (a short bar and the number)
// and the top issue. The row's button picks it, which highlights its dots on the map; the arrow beside it opens the
// row's summary and its finer clusters.
import { useMemo, useState } from "react";
import type { NaTreeNode } from "../api/types";
import { formatInt } from "./format";
import { cx } from "./ui";

/** The row's name: the server's ("Cluster 3", "Cluster 3.2", "Noise cluster 1"); the root reads "All conversations". */
export const nodeName = (n: NaTreeNode) => (n.level === 0 ? "All conversations" : n.name);
const percent = (f: number) => `${Math.round(f * 100)}%`;
const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600";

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
  return (
    <li data-cluster={node.cluster_key} data-level={node.level}>
      <div className={cx("flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md py-1.5 pr-2", picked && "bg-indigo-50")}
        style={{ paddingLeft: `${depth * 1.5 + 0.25}rem` }}>
        <button type="button" aria-label={`${isOpen ? "Collapse" : "Expand"} ${name}`} aria-expanded={isOpen} onClick={() => toggle(node.cluster_key)}
          className={cx("w-6 shrink-0 rounded text-slate-500 hover:text-slate-900", FOCUS)}>
          <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span>
        </button>
        <button type="button" aria-pressed={picked} onClick={() => onSelect(picked ? null : node)}
          className={cx("min-w-32 rounded text-left font-medium text-slate-900 hover:underline", FOCUS)}>
          {name}
        </button>
        <span className="w-32 shrink-0 text-sm text-slate-600">{formatInt(node.size)} conversations</span>
        <span className="flex w-40 shrink-0 items-center gap-2 text-sm text-slate-700">
          <span aria-hidden="true" className="h-2 flex-1 overflow-hidden rounded-full bg-slate-100">
            <span className="block h-full rounded-r bg-red-600" style={{ width: `${Math.round(node.defeat_rate * 100)}%` }} />
          </span>
          <span className="w-10 text-right tabular-nums" aria-label={`Went badly ${percent(node.defeat_rate)}`}>{percent(node.defeat_rate)}</span>
        </span>
        <span className="min-w-0 flex-1 text-sm text-slate-700">{node.top_issue}</span>
      </div>
      {isOpen && (
        <>
          <p className="py-1 text-sm text-slate-600" style={{ paddingLeft: `${depth * 1.5 + 2.25}rem` }}>{node.summary}</p>
          {children.length > 0 && (
            <ul className="space-y-0.5">
              {children.map((c) => <Row key={c.cluster_key} node={c} kids={kids} depth={depth + 1} selected={selected}
                onSelect={onSelect} open={open} toggle={toggle} />)}
            </ul>
          )}
        </>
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
    <div className="space-y-2">
      <div aria-hidden="true" className="flex flex-wrap gap-x-3 pl-1 text-xs font-medium text-slate-500">
        <span className="w-6" /><span className="min-w-32">Cluster</span><span className="w-32">Size</span>
        <span className="w-40">Went badly</span><span>Top issue</span>
      </div>
      <ul aria-label="Cluster tree" className="space-y-0.5">
        {roots.map((r) => <Row key={r.cluster_key} node={r} kids={kids} depth={0} selected={selected} onSelect={onSelect}
          open={open} toggle={toggle} />)}
      </ul>
      <p className="text-sm text-slate-600">Pick a cluster to light up its conversations on the map. Pick it again to clear.</p>
    </div>
  );
}
