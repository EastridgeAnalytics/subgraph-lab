// One client for every screen. With the mock switch on, it answers from src/api/mock.ts and never calls the lab.
// The switch: VITE_MOCK_API=1 at build time, or ?mock=1 in the address bar, or setMock(true) in tests.
import type * as T from "./types";
import { mockHandler } from "./mock";

let mockOverride: boolean | null = null;
export function setMock(on: boolean | null) { mockOverride = on; }
export function isMock(): boolean {
  if (mockOverride !== null) return mockOverride;
  if (import.meta.env.VITE_MOCK_API === "1") return true;
  return typeof window !== "undefined" && new URLSearchParams(window.location.search).get("mock") === "1";
}

// The next action example. The server answers 404 for its routes while the example is off; the mock does the same unless
// it is switched on: setMockNextAction(true) in tests, or ?next=1 in the address bar beside ?mock=1.
let mockNextActionOverride: boolean | null = null;
export function setMockNextAction(on: boolean | null) { mockNextActionOverride = on; }
export function isMockNextAction(): boolean {
  if (mockNextActionOverride !== null) return mockNextActionOverride;
  return typeof window !== "undefined" && new URLSearchParams(window.location.search).get("next") === "1";
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

/** A page of a results list (the lab's `limit` 1 to 1000, default 100, and `offset` from 0). Neither given means the lab's first page. */
export interface Paging { limit?: number; offset?: number }

function pagingQuery(page?: Paging): string {
  const q = new URLSearchParams();
  if (page?.limit !== undefined) q.set("limit", String(page.limit));
  if (page?.offset !== undefined) q.set("offset", String(page.offset));
  const text = q.toString();
  return text ? `?${text}` : "";
}

async function call<R>(method: "GET" | "POST", path: string, body?: unknown): Promise<R> {
  if (isMock()) {
    if (path.startsWith("/api/next-action") && !isMockNextAction()) throw new ApiError(404, "Not Found");
    return mockHandler(method, path, body) as Promise<R>;
  }
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail ?? detail; } catch { /* not JSON */ }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<R>;
}

export const api = {
  health: () => call<T.Health>("GET", "/api/health"),
  connectTest: (b: T.ConnectTest) => call<T.ConnectResult>("POST", "/api/connect/test", b),
  connectUse: (b: T.ConnectTest) => call<T.ConnectResult>("POST", "/api/connect/use", b),
  connection: () => call<T.ConnectResult>("GET", "/api/connect"),
  sliceEstimate: (b: T.SliceRequest) => call<T.SliceEstimate>("POST", "/api/slice/estimate", b),
  sliceRun: (b: T.SliceRequest) => call<T.RunStarted>("POST", "/api/slice/run", b),
  models: () => call<T.ModelsList>("GET", "/api/models"),
  source: (name: string) => call<T.SourceFile>("GET", `/api/models/${encodeURIComponent(name)}/source`),
  startRun: (recipe: T.Recipe) => call<T.RunStarted>("POST", "/api/runs", { recipe }),
  runs: () => call<T.RunsList>("GET", "/api/runs"),
  run: (id: string) => call<T.RunManifest>("GET", `/api/runs/${id}`),
  resume: (id: string) => call<T.RunStarted>("POST", `/api/runs/${id}/resume`),
  accounts: (id: string, page?: Paging) => call<T.AccountsPage>("GET", `/api/runs/${id}/results/accounts${pagingQuery(page)}`),
  communities: (id: string, page?: Paging) =>
    call<T.CommunitiesPage>("GET", `/api/runs/${id}/results/communities${pagingQuery(page)}`),
  community: (id: string, key: string) => call<T.CommunityDetail>("GET", `/api/runs/${id}/results/community/${key}`),
  review: (id: string) => call<T.Review>("GET", `/api/runs/${id}/review`),
  push: (id: string, confirm: boolean) => call<T.PushResult>("POST", `/api/runs/${id}/push`, { confirm }),
  disposition: (id: string, b: T.DispositionRequest) => call<T.DispositionResult>("POST", `/api/runs/${id}/dispositions`, b),
  timeline: (id: string, asOf?: string) =>
    call<T.Timeline>("GET", `/api/runs/${id}/timeline${asOf ? `?as_of=${encodeURIComponent(asOf)}` : ""}`),
  code: (id: string) => call<T.ShowCode>("GET", `/api/runs/${id}/code`),

  // The next action example (routes under /api/next-action).
  naSliceEstimate: (b: T.NaSliceRequest) => call<T.NaSliceEstimate>("POST", "/api/next-action/slice/estimate", b),
  naRuns: () => call<T.NextActionRunsList>("GET", "/api/next-action/runs"),
  naStart: () => call<T.NextActionRunStarted>("POST", "/api/next-action/runs", { spec: { source: "neo4j" } }),
  naRun: (id: string) => call<T.RunManifest>("GET", `/api/next-action/runs/${encodeURIComponent(id)}`),
  naMapPoints: (id: string) => call<T.NaMapPoints>("GET", `/api/next-action/runs/${encodeURIComponent(id)}/map/points`),
  naMapTree: (id: string) => call<T.NaMapTree>("GET", `/api/next-action/runs/${encodeURIComponent(id)}/map/tree`),
  naConversations: (id: string, split: "test" | "holdout") =>
    call<T.NaConversations>("GET", `/api/next-action/runs/${encodeURIComponent(id)}/conversations?split=${split}`),
  naConversation: (id: string, conversationId: string) =>
    call<T.NaConversationDetail>("GET", `/api/next-action/runs/${encodeURIComponent(id)}/conversations/${encodeURIComponent(conversationId)}`),
  naReview: (id: string) => call<T.NextActionReview>("GET", `/api/next-action/runs/${encodeURIComponent(id)}/review`),
  naPush: (id: string, confirm: boolean) =>
    call<T.PushResult>("POST", `/api/next-action/runs/${encodeURIComponent(id)}/push`, { confirm }),

  // General Enrichment (routes under /api/enrichment).
  enrichSchema: () => call<T.EnrichSchemaInfo>("GET", "/api/enrichment/schema"),
  enrichSliceEstimate: (b: T.EnrichSliceRequest) => call<T.EnrichSliceEstimate>("POST", "/api/enrichment/slice/estimate", b),
  enrichRuns: () => call<T.EnrichRunsList>("GET", "/api/enrichment/runs"),
  enrichStart: (b: T.EnrichRunRequest) => call<T.EnrichRunStarted>("POST", "/api/enrichment/runs", b),
  enrichRun: (id: string) => call<T.EnrichManifest>("GET", `/api/enrichment/runs/${encodeURIComponent(id)}`),
  enrichResults: (id: string) => call<T.EnrichResults>("GET", `/api/enrichment/runs/${encodeURIComponent(id)}/results`),
  enrichReview: (id: string) => call<T.EnrichReview>("GET", `/api/enrichment/runs/${encodeURIComponent(id)}/review`),
  enrichPush: (id: string, confirm: boolean) =>
    call<T.PushResult>("POST", `/api/enrichment/runs/${encodeURIComponent(id)}/push`, { confirm }),
};
