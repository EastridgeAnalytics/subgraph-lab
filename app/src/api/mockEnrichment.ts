// Mock responses for General Enrichment (/api/enrichment/*) used in tests and ?mock=1 mode.
import type * as T from "./types";

export const enrichMockRunIds = {
  done: "run-20261211T080000Z-enr01",
} as const;

export const mockEnrichAlgorithms: T.EnrichAlgorithmInfo[] = [
  { id: "pagerank", name: "PageRank", group: "centrality", properties: ["pagerank"], description: "Influence score of each node from incoming and outgoing links." },
  { id: "louvain", name: "Louvain communities", group: "community", properties: ["community"], description: "Modularity-based community ID for each node (largest first)." },
  { id: "betweenness", name: "Betweenness centrality", group: "centrality", properties: ["betweenness"], description: "How often a node bridges shortest paths between other nodes." },
  { id: "wcc", name: "Weakly connected components", group: "community", properties: ["component"], description: "Connected island ID (largest component is 0)." },
  { id: "degree", name: "Degree centrality", group: "centrality", properties: ["degree", "degree_centrality"], description: "Connection count and normalized degree centrality." },
  { id: "triangles", name: "Triangle count & clustering", group: "community", properties: ["triangles", "clustering"], description: "Closed triangles and local clustering coefficient." },
  { id: "node2vec", name: "Node2Vec embeddings", group: "embedding", properties: ["embedding"], description: "Structural vector embedding written as a float list property." },
];

export const mockEnrichSchema: T.EnrichSchemaInfo = {
  labels: ["Account", "Device", "Conversation", "Asset", "Issue"],
  relationship_types: ["TX", "USES_DEVICE", "REPORTED", "ABOUT_ASSET"],
  label_keys: { Account: "account_id", Device: "device_id", Conversation: "conversation_id", Asset: "asset_id", Issue: "issue_id" },
  weight_property_candidates: ["amount", "count"],
  vector_indexes: [],
  fulltext_indexes: [],
  presets: [
    {
      id: "payments-core",
      title: "Payment network (Accounts & TX)",
      mode: "cypher",
      description: "Pull active payment paths between accounts to score influence and detect rings.",
      query: "MATCH (a:Account)-[t:TX]->(b:Account)\nRETURN a, t, b\nLIMIT 600",
      k: 40,
      hops: 1,
    },
    {
      id: "search-restarts",
      title: "Search: restarting devices",
      mode: "search",
      description: "Find conversations mentioning restart or escalation and expand 1 hop.",
      text: "restarts on its own or asked for a person",
      search_label: "Conversation",
      k: 40,
      hops: 1,
    },
  ],
  algorithms: mockEnrichAlgorithms,
};

export const mockEnrichManifest: T.EnrichManifest = {
  run_id: enrichMockRunIds.done,
  pack: "enrichment",
  recipe_hash: "enr12345",
  created_at: "2026-12-11T08:00:00Z",
  finished_at: "2026-12-11T08:00:09Z",
  status: "done",
  prefix: "gds_",
  mode: "cypher",
  algorithms: ["pagerank", "louvain", "betweenness", "wcc", "degree", "triangles", "node2vec"],
  label_keys: { Account: "account_id", Device: "device_id" },
  routes: { pull: "bolt" },
  fallbacks: [],
  steps: [
    { name: "pull", status: "done", started_at: "2026-12-11T08:00:00Z", finished_at: "2026-12-11T08:00:02Z", counts: { nodes: 148, relationships: 312, labels: 2 }, note: "Extracted 148 nodes and 312 relationships via read-only Cypher." },
    { name: "enrich", status: "done", started_at: "2026-12-11T08:00:02Z", finished_at: "2026-12-11T08:00:06Z", counts: { nodes: 148, algorithms: 7, communities: 6, components: 2, embedding_dim: 32 }, note: "7 algorithms in 3.8s, embeddings via pyg_node2vec" },
    { name: "stage", status: "done", started_at: "2026-12-11T08:00:06Z", finished_at: "2026-12-11T08:00:07Z", counts: { labels: 2, rows: 148 } },
    { name: "review", status: "done", started_at: "2026-12-11T08:00:07Z", finished_at: "2026-12-11T08:00:09Z", counts: { entities: 2, rows: 148, missing_on_master: 0, conflicts: 0 } },
    { name: "push", status: "pending", counts: {} },
  ],
  push: [],
  counts: {},
};

export const mockEnrichResults: T.EnrichResults = {
  run_id: enrichMockRunIds.done,
  prefix: "gds_",
  algorithms: ["pagerank", "louvain", "betweenness", "wcc", "degree", "triangles", "node2vec"],
  total_nodes: 148,
  total_relationships: 312,
  enriched_nodes: 148,
  communities_count: 6,
  components_count: 2,
  max_pagerank: 0.0842,
  embedding_dim: 32,
  label_keys: { Account: "account_id", Device: "device_id" },
  communities: [
    { community: 0, size: 42, top_label: "Account", mean_pagerank: 0.0241, top_node: "A0001287" },
    { community: 1, size: 35, top_label: "Account", mean_pagerank: 0.0184, top_node: "A0000897" },
    { community: 2, size: 28, top_label: "Account", mean_pagerank: 0.0149, top_node: "A0001723" },
  ],
  nodes: [
    { node_id: "n1", label: "Account", key_prop: "account_id", key_value: "A0001287", props_preview: "ring: ring_1 · country: US", pagerank: 0.0842, community: 0, betweenness: 0.241, component: 0, degree: 14, degree_centrality: 0.095, triangles: 6, clustering: 0.48, embedding_dim: 32, embedding_preview: "[0.214, -0.109, 0.342, 0.088, ...]" },
    { node_id: "n2", label: "Account", key_prop: "account_id", key_value: "A0000897", props_preview: "ring: ring_1 · country: US", pagerank: 0.0615, community: 0, betweenness: 0.184, component: 0, degree: 11, degree_centrality: 0.075, triangles: 4, clustering: 0.42, embedding_dim: 32, embedding_preview: "[0.198, -0.095, 0.311, 0.062, ...]" },
    { node_id: "n3", label: "Account", key_prop: "account_id", key_value: "A0001723", props_preview: "ring: none · country: GB", pagerank: 0.0521, community: 1, betweenness: 0.122, component: 0, degree: 9, degree_centrality: 0.061, triangles: 3, clustering: 0.36, embedding_dim: 32, embedding_preview: "[-0.145, 0.278, -0.044, 0.191, ...]" },
    { node_id: "n4", label: "Device", key_prop: "device_id", key_value: "D0000896", props_preview: "os: iOS", pagerank: 0.0478, community: 0, betweenness: 0.195, component: 0, degree: 8, degree_centrality: 0.054, triangles: 2, clustering: 0.29, embedding_dim: 32, embedding_preview: "[0.221, -0.118, 0.329, 0.077, ...]" },
  ],
  graph_nodes: [
    { id: "n1", label: "Account", props: { display_key: "A0001287", pagerank: 0.0842, community: 0, betweenness: 0.241, component: 0, degree: 14, triangles: 6 } },
    { id: "n2", label: "Account", props: { display_key: "A0000897", pagerank: 0.0615, community: 0, betweenness: 0.184, component: 0, degree: 11, triangles: 4 } },
    { id: "n3", label: "Account", props: { display_key: "A0001723", pagerank: 0.0521, community: 1, betweenness: 0.122, component: 0, degree: 9, triangles: 3 } },
    { id: "n4", label: "Device", props: { display_key: "D0000896", pagerank: 0.0478, community: 0, betweenness: 0.195, component: 0, degree: 8, triangles: 2 } },
  ],
  graph_edges: [
    { source: "n1", target: "n2", type: "TX", props: {} },
    { source: "n2", target: "n3", type: "TX", props: {} },
    { source: "n1", target: "n4", type: "USES_DEVICE", props: {} },
    { source: "n2", target: "n4", type: "USES_DEVICE", props: {} },
  ],
};

export const mockEnrichReview: T.EnrichReview = {
  run_id: enrichMockRunIds.done,
  prefix: "gds_",
  algorithms: ["pagerank", "louvain", "betweenness", "wcc", "degree", "triangles", "node2vec"],
  label_keys: { Account: "account_id", Device: "device_id" },
  plan: [
    { entity: "Account", kind: "node", total: 120, created: 0, updated: 120, skipped: 0, batches: 1, landed: false },
    { entity: "Device", kind: "node", total: 28, created: 0, updated: 28, skipped: 0, batches: 1, landed: false },
  ],
  plan_text: "relate push --dry-run (nothing was sent)\nnode Account 120 rows 1 batch\nnode Device 28 rows 1 batch",
  staged: { enrich_account: 120, enrich_device: 28 },
  missing_on_master: { Account: 0, Device: 0 },
  conflicts: {},
  constraints_to_create: ["EnrichmentRun.run_id"],
  push_requested_at: null,
  check_queries: [
    {
      name: "Top enriched nodes",
      description: "Inspect the enriched Account nodes stamped by this run.",
      cypher: `MATCH (n:Account {gds_run_id: '${enrichMockRunIds.done}'})\nRETURN n.account_id AS key, n.gds_pagerank AS pagerank, n.gds_community AS community\nORDER BY n.gds_pagerank DESC LIMIT 25`,
    },
    {
      name: "Run audit & counts",
      description: "Verify the EnrichmentRun marker and total enriched nodes across labels.",
      cypher: `MATCH (r:EnrichmentRun {run_id: '${enrichMockRunIds.done}'})\nOPTIONAL MATCH (n) WHERE n.gds_run_id = r.run_id\nRETURN r.run_id AS run_id, count(n) AS enriched_nodes`,
    },
  ],
};

let pushed = false;

export function mockEnrichmentAnswer(method: string, path: string, body?: unknown): unknown {
  const p = path.split("?")[0];
  if (method === "GET" && p === "/api/enrichment/schema") return mockEnrichSchema;
  if (method === "POST" && p === "/api/enrichment/slice/estimate") {
    const req = (body ?? {}) as T.EnrichSliceRequest;
    const isSearch = req.mode === "search";
    return {
      mode: req.mode || "cypher",
      nodes: isSearch ? 94 : 148,
      relationships: isSearch ? 186 : 312,
      memory_bytes: isSearch ? 189_000 : 308_000,
      over_cap: false,
      cap: 200_000,
      hops: isSearch ? (req.hops ?? 1) : null,
      labels: [
        { label: "Account", count: isSearch ? 72 : 120, key_prop: "account_id", writable: true },
        { label: "Device", count: isSearch ? 22 : 28, key_prop: "device_id", writable: true },
      ],
      keyed_labels: { Account: "account_id", Device: "device_id" },
      unkeyed_labels: [],
      weight_property_candidates: ["amount", "count"],
      sample_nodes: [
        { label: "Account", key_prop: "account_id", key_value: "A0001287", preview: "country: US · status: active", score: isSearch ? 0.0312 : null, found_by: isSearch ? ["vector", "fulltext"] : [] },
        { label: "Device", key_prop: "device_id", key_value: "D0000896", preview: "os: iOS", score: isSearch ? 0.0289 : null, found_by: isSearch ? ["fulltext"] : [] },
      ],
      note: isSearch
        ? "Matched 40 seeds, kept top 40 with 1-hop context."
        : "Extracted 148 nodes and 312 relationships via read-only Cypher.",
    } satisfies T.EnrichSliceEstimate;
  }
  if (method === "GET" && p === "/api/enrichment/runs") {
    return {
      runs: [{
        run_id: enrichMockRunIds.done,
        status: "done",
        created_at: mockEnrichManifest.created_at,
        finished_at: mockEnrichManifest.finished_at,
        mode: mockEnrichManifest.mode,
        algorithms: mockEnrichManifest.algorithms,
        prefix: mockEnrichManifest.prefix,
        nodes: 148,
        relationships: 312,
        pushed,
      }],
    } satisfies T.EnrichRunsList;
  }
  if (method === "POST" && p === "/api/enrichment/runs") {
    pushed = false;
    return { run_id: enrichMockRunIds.done, status: "running" } satisfies T.EnrichRunStarted;
  }
  const m = /^\/api\/enrichment\/runs\/([^/]+)(?:\/(results|review|push))?$/.exec(p);
  if (m) {
    const [, id, tail] = m;
    if (!tail && method === "GET") {
      return {
        ...mockEnrichManifest,
        run_id: id,
        steps: mockEnrichManifest.steps.map((s) => (s.name === "push" && pushed ? { ...s, status: "done", counts: { rows: 148 } } : s)),
      } satisfies T.EnrichManifest;
    }
    if (tail === "results" && method === "GET") return { ...mockEnrichResults, run_id: id } satisfies T.EnrichResults;
    if (tail === "review" && method === "GET") return { ...mockEnrichReview, run_id: id } satisfies T.EnrichReview;
    if (tail === "push" && method === "POST") {
      if ((body as { confirm?: boolean } | undefined)?.confirm !== true) {
        throw new Error("Push refused: confirm is not set. Nothing was sent.");
      }
      pushed = true;
      return {
        run_id: id,
        pushed: true,
        resumed: false,
        waiting_for_person: false,
        entities: mockEnrichReview.plan.map((e) => ({ ...e, landed: true })),
        message: "Pushed 2 entities. EnrichmentRun written last.",
      } satisfies T.PushResult;
    }
  }
  throw new Error(`no enrichment mock for ${method} ${p}`);
}
