// The REST contract (lab/contracts/api.py, lab/packs/fraud/contracts/api.py, lab/packs/next_action/contracts/api.py) as TypeScript. Only the director changes it, with a decision on 08.
// Keep field names identical to the Python models.

export type Route = "relate" | "bolt";
export type StepStatus = "pending" | "running" | "done" | "failed" | "skipped";
export type Disposition = "confirmed" | "false_positive" | "needs_more";

export interface Health { ok: boolean; version: string; relate: string }

export interface ConnectTest { uri?: string; username?: string; password?: string; database?: string }
export interface ConnectResult {
  ok: boolean; neo4j_version?: string | null; edition?: string | null; query_uri?: string | null;
  pull_route?: Route | null; message: string;
}

export interface PullSpec {
  mode: "schema" | "cypher"; labels?: string[]; types?: string[]; since?: string | null; until?: string | null;
  query?: string | null; params?: Record<string, unknown>;
}
export interface SearchSpec { text?: string | null; account?: string | null; k?: number | null; hops?: number | null }
export interface IdentifierLink { rel_type: string; label: string; key: string; kind: "device" | "email" | "address" | "phone" | "other" }
export interface GraphMapping {
  account_label: string; account_key: string; account_opened?: string | null; payment_type: string; payment_key: string;
  payment_amount: string; payment_time: string; identifiers: IdentifierLink[];
}
export interface Recipe {
  name: string; graph?: GraphMapping; pull: PullSpec; search?: SearchSpec | null; models: string[];
  /** Decision 40: the factor ids this run scores with. Absent or null means every factor in the factor file. */
  factors?: string[] | null;
  summaries: boolean; write_back?: Record<string, boolean>;
}
export interface SliceRequest { run_id?: string | null; recipe?: Recipe; pull?: PullSpec | null; search?: SearchSpec | null }
export interface Hit { key: string; rrf: number; found_by: ("vector" | "fulltext")[] }
export interface SliceEstimate {
  mode: "schema" | "cypher" | "search"; hits: Hit[]; hops?: number | null; nodes: number; relationships: number;
  memory_bytes: number; over_cap: boolean; cap: number; note?: string | null;
}

export interface Step {
  name: string; status: StepStatus; started_at?: string | null; finished_at?: string | null;
  counts: Record<string, number>; note?: string | null;
}
export interface Fallback { step: string; route: Route; reason: string; at: string }
export interface PushEntity {
  entity: string; kind: string; total: number; created: number; updated: number; skipped: number;
  batches: number; landed: boolean; error?: string | null;
}
export interface RunManifest {
  run_id: string; recipe_hash: string; created_at: string; finished_at?: string | null; status: StepStatus;
  routes: Record<string, Route>; fallbacks: Fallback[]; steps: Step[]; push: PushEntity[];
  counts: Record<string, number>; model_hash?: string | null; factor_version?: string | null;
  /** Decision 54: when an agent asked for the push. A person confirms it. */
  push_requested_at?: string | null;
}
export interface RunStarted { run_id: string }
export interface RunsList { runs: RunManifest[] }

export interface Factor {
  id: string; name: string; kind: "cypher" | "python" | "model"; query?: string | null; function?: string | null;
  source?: string | null; threshold?: number | null; weight: number; description?: string | null;
}
export interface ModelInfo { name: string; kind: "model" | "factor"; description: string; code_path: string; factor?: Factor | null }
export interface SourceFile { name: string; path: string; language: "cypher" | "python" | "yaml"; text: string }
export interface ModelsList { models: ModelInfo[]; factor_version: string; policy: Record<string, unknown> }

export interface AccountRow {
  key: string; risk_score: number; risk_score_model?: number | null; risk_score_rules?: number | null;
  factors: { id: string; score: number; weight: number }[]; community_key?: string | null;
  alert_key?: string | null; disposition?: Disposition | null;
}
export interface AccountsPage { total: number; rows: AccountRow[] }
export interface CommunityRow {
  key: string; size: number; score: number; summary?: string | null; summary_source?: string | null;
  disposition?: Disposition | null;
}
export interface CommunitiesPage { total: number; rows: CommunityRow[] }

export interface SharedIdentifier { kind: string; key: string; members_sharing: number }
export interface Evidence {
  subject: "community" | "alert"; key: string; run_id: string; member_count: number; member_keys: string[];
  score: number; score_parts: Record<string, number>; shared_identifiers: SharedIdentifier[];
  money: { inflow: number; outflow: number; internal: number; cycles: number; first_at?: string | null;
           last_at?: string | null; span_hours?: number | null };
  factors: { factor_id: string; name: string; accounts: number; evidence_ids: string[] }[];
  top_members: { key: string; score: number }[];
  comparison: { communities_in_slice: number; score_rank: number; median_size: number; median_score: number };
}
export interface Summary {
  key: string; text: string; source: "api" | "agent" | "template"; model?: string | null; evidence_hash: string;
  checks: Record<string, boolean>; failed_reason?: string | null;
}
export interface GraphNode { id: string; label: string; props: Record<string, unknown> }
export interface GraphEdge { source: string; target: string; type: string; props: Record<string, unknown> }
export interface CommunityDetail {
  row: CommunityRow; score_parts: Record<string, number>; evidence: Evidence; summary?: Summary | null;
  nodes: GraphNode[]; edges: GraphEdge[]; similar: CommunityRow[];
}

export interface Delta {
  new_alerts: number; new_communities: number; accounts_scored: number; score_changes: Record<string, number>;
  missing_remote_keys: number; sampled: number; vectors: number; dispositions: number; bytes_estimate: number;
}
export interface Review {
  run_id: string; plan: PushEntity[]; plan_text: string; delta: Delta;
  /** Decision 54: when an agent asked for this push, while the push is not done. */
  push_requested_at?: string | null;
}
export interface PushResult {
  run_id: string; pushed: boolean; entities: PushEntity[]; resumed: boolean;
  /** Decision 54: the agent's tool asked for the push and sent nothing; a person confirms it. */
  waiting_for_person: boolean;
  message: string;
}
export interface DispositionRequest { kind: "account" | "alert" | "community"; key: string; disposition: Disposition; by: string }
export interface DispositionResult { ok: boolean; staged: boolean }
export interface TimelinePoint { at: string; accounts: number; payments: number; amount: number }
export interface Timeline { start: string; end: string; as_of?: string | null; points: TimelinePoint[] }
export interface ShowCode { recipe_yaml: string; python: string }

// ---- The next action example (routes under /api/next-action). Served only while the example is switched on. ----------
export type NaOutcome = "resolved" | "handed_off" | "asked_for_person" | "abandoned";
export type NaSplit = "train" | "test" | "holdout";
export type NaReaction = "helped" | "neutral" | "unhelpful";

export interface NextActionRunSummary {
  run_id: string; status: StepStatus; created_at: string; finished_at: string | null; steps_done: number; steps_total: number;
}
export interface NextActionRunsList { runs: NextActionRunSummary[] }
export interface NextActionRunStarted { run_id: string; status: "queued" | "done" }
export interface NextActionReview {
  run_id: string; plan: PushEntity[]; plan_text: string; staged: Record<string, number>;
  missing_on_master: Record<string, number>; push_requested_at: string | null;
}

export interface NaMapPoint {
  conversation_id: string; x: number; y: number; cluster: number; cluster_key: string | null; fine_cluster_key: string | null;
  outcome: NaOutcome; defeat: boolean; issue: string; split: NaSplit; turns: number;
  /** On a scale from 0 to 100, shown as a whole number. */
  quality: number;
}
export interface NaMapPoints { run_id: string; points: NaMapPoint[] }
export interface NaTreeNode {
  cluster_key: string; parent_key: string | null; level: 0 | 1 | 2; size: number; headline: boolean; label: number | null;
  /** "All", "Cluster 3", "Cluster 3.2" (the 2nd finer cluster under headline 3), "Noise cluster 1" (one under the root). */
  name: string;
  /** A fraction from 0 to 1. */
  defeat_rate: number;
  /** On a scale from 0 to 100. */
  mean_quality: number;
  top_issue: string; summary: string; x: number; y: number;
}
export interface NaMapTree { run_id: string; nodes: NaTreeNode[] }

export interface NaConversationRow {
  conversation_id: string; issue: string; outcome: string; defeat: boolean; cluster: number;
  replay_outcome: string | null; replay_defeat: boolean | null;
}
export interface NaConversations { run_id: string; conversations: NaConversationRow[] }
export interface NaDevice { product: string; family: string; firmware: string }
export interface NaRecommendation { action_id: string; name: string; score: number; rank: number }
export interface NaLoggedTurn {
  index: number; turn_id: string; action_id: string; action_name: string; reaction: NaReaction; recommendations: NaRecommendation[];
}
export interface NaReplayStep { index: number; action_id: string; action_name: string; reaction: string }
export interface NaReplay { outcome: string; defeat: boolean; quality: number; steps: NaReplayStep[] }
export interface NaConversationDetail {
  conversation_id: string; issue_reported: string; issue_detected: string; device: NaDevice | null; split: string;
  outcome: string; defeat: boolean; quality: number; logged: NaLoggedTurn[]; logged_path: string;
  replay: NaReplay | null; replay_path: string | null;
}
export interface NaSliceRequest {
  mode: "schema" | "cypher" | "search";
  labels?: string[];
  family?: string | null;
  outcome?: "all" | "defeat" | "resolved" | null;
  since?: string | null;
  until?: string | null;
  query?: string | null;
  text?: string | null;
  k?: number | null;
  hops?: number | null;
}
export interface NaSliceHit {
  conversation_id: string;
  issue: string;
  device: string;
  outcome: string;
  rrf?: number | null;
  found_by?: string[];
}
export interface NaSliceEstimate {
  mode: "schema" | "cypher" | "search";
  conversations: number;
  nodes: number;
  relationships: number;
  memory_bytes: number;
  over_cap: boolean;
  cap: number;
  hops?: number | null;
  hits: NaSliceHit[];
  note?: string | null;
}

// ---- General Enrichment (/api/enrichment) ------------------------------------------------------------------------
export type EnrichAlgorithmId = "pagerank" | "louvain" | "betweenness" | "wcc" | "degree" | "triangles" | "node2vec";
export type EnrichSliceMode = "cypher" | "search";

export interface EnrichAlgorithmInfo {
  id: EnrichAlgorithmId;
  name: string;
  group: "centrality" | "community" | "embedding";
  properties: string[];
  description: string;
}

export interface EnrichPreset {
  id: string;
  title: string;
  mode: EnrichSliceMode;
  description: string;
  query?: string | null;
  text?: string | null;
  search_label?: string | null;
  k: number;
  hops: number;
}

export interface EnrichIndexInfo {
  name: string;
  type: string;
  labels: string[];
  properties: string[];
}

export interface EnrichSchemaInfo {
  labels: string[];
  relationship_types: string[];
  label_keys: Record<string, string>;
  weight_property_candidates?: string[];
  vector_indexes: EnrichIndexInfo[];
  fulltext_indexes: EnrichIndexInfo[];
  presets: EnrichPreset[];
  algorithms: EnrichAlgorithmInfo[];
}

export interface EnrichSliceRequest {
  mode: EnrichSliceMode;
  query?: string | null;
  text?: string | null;
  search_label?: string | null;
  k?: number;
  hops?: number;
}

export interface EnrichSampleNode {
  label: string;
  key_prop?: string | null;
  key_value?: string | number | null;
  preview: string;
  score?: number | null;
  found_by: string[];
}

export interface EnrichLabelCount {
  label: string;
  count: number;
  key_prop?: string | null;
  writable: boolean;
}

export interface EnrichSliceEstimate {
  mode: EnrichSliceMode;
  nodes: number;
  relationships: number;
  memory_bytes: number;
  over_cap: boolean;
  cap: number;
  hops?: number | null;
  labels: EnrichLabelCount[];
  keyed_labels: Record<string, string>;
  unkeyed_labels: string[];
  weight_property_candidates?: string[];
  sample_nodes: EnrichSampleNode[];
  note?: string | null;
}

export interface EnrichRunRequest {
  slice: EnrichSliceRequest;
  algorithms: EnrichAlgorithmId[];
  prefix: string;
  weight_property?: string | null;
  target_labels?: string[];
  embedding_dim?: number;
}

export interface EnrichRunStarted {
  run_id: string;
  status: StepStatus;
}

export interface EnrichRunSummary {
  run_id: string;
  status: StepStatus;
  created_at: string;
  finished_at?: string | null;
  mode: EnrichSliceMode;
  algorithms: string[];
  prefix: string;
  weight_property?: string | null;
  nodes: number;
  relationships: number;
  pushed: boolean;
}

export interface EnrichRunsList {
  runs: EnrichRunSummary[];
}

export interface EnrichManifest extends RunManifest {
  pack: string;
  prefix: string;
  mode: EnrichSliceMode;
  algorithms: string[];
  weight_property?: string | null;
  label_keys: Record<string, string>;
}

export interface EnrichNodeRow {
  node_id: string;
  label: string;
  key_prop: string;
  key_value: string | number;
  props_preview?: string;
  pagerank?: number | null;
  community?: number | null;
  betweenness?: number | null;
  component?: number | null;
  degree?: number | null;
  degree_centrality?: number | null;
  triangles?: number | null;
  clustering?: number | null;
  embedding_dim?: number | null;
  embedding_preview?: string | null;
}

export interface EnrichCommunitySummary {
  community: number;
  size: number;
  top_label: string;
  mean_pagerank?: number | null;
  top_node: string;
}

export interface EnrichResults {
  run_id: string;
  prefix: string;
  algorithms: string[];
  weight_property?: string | null;
  total_nodes: number;
  total_relationships: number;
  enriched_nodes: number;
  communities_count?: number | null;
  components_count?: number | null;
  max_pagerank?: number | null;
  embedding_dim?: number | null;
  label_keys: Record<string, string>;
  communities: EnrichCommunitySummary[];
  nodes: EnrichNodeRow[];
  graph_nodes: GraphNode[];
  graph_edges: GraphEdge[];
}

export interface EnrichCheckQuery {
  name: string;
  description: string;
  cypher: string;
}

export interface EnrichReview {
  run_id: string;
  prefix: string;
  algorithms: string[];
  weight_property?: string | null;
  label_keys: Record<string, string>;
  plan: PushEntity[];
  plan_text: string;
  staged: Record<string, number>;
  missing_on_master: Record<string, number>;
  conflicts: Record<string, number>;
  constraints_to_create: string[];
  push_requested_at?: string | null;
  check_queries: EnrichCheckQuery[];
}
