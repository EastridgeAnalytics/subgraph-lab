// Active General Enrichment run id persisted in localStorage, isolated from Fraud and Next Action runs.
import { useSyncExternalStore } from "react";

export const ENRICH_STORAGE_KEY = "subgraph-lab.enrichment-run";
const listeners = new Set<() => void>();

function read(): string | null {
  try { return window.localStorage.getItem(ENRICH_STORAGE_KEY) || null; } catch { return null; }
}

export function setEnrichRunId(id: string | null) {
  try {
    if (id) window.localStorage.setItem(ENRICH_STORAGE_KEY, id);
    else window.localStorage.removeItem(ENRICH_STORAGE_KEY);
  } catch { /* storage blocked */ }
  listeners.forEach((l) => l());
}

export function useEnrichRunId(): string | null {
  return useSyncExternalStore((cb) => { listeners.add(cb); return () => { listeners.delete(cb); }; }, read, () => null);
}
