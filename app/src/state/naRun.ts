// The run the Next action screen is on, kept in localStorage so the menu's link to it can carry `?run=`. This is not the
// run context's run: that one belongs to the first example, and the two never share an id.
import { useSyncExternalStore } from "react";

export const NA_STORAGE_KEY = "subgraph-lab.next-action-run";
const listeners = new Set<() => void>();

function read(): string | null {
  try { return window.localStorage.getItem(NA_STORAGE_KEY) || null; } catch { return null; }
}

export function setNaRunId(id: string | null) {
  try {
    if (id) window.localStorage.setItem(NA_STORAGE_KEY, id); else window.localStorage.removeItem(NA_STORAGE_KEY);
  } catch { /* storage blocked: the link just carries no run */ }
  listeners.forEach((l) => l());
}

export function useNaRunId(): string | null {
  return useSyncExternalStore((cb) => { listeners.add(cb); return () => { listeners.delete(cb); }; }, read, () => null);
}
