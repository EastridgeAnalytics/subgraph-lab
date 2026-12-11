// Mock answers for the next action example (routes under /api/next-action). Deterministic: every number is generated in
// code from a fixed seed, and every one is invented for the mock, not measured. The client answers 404 for these routes
// unless the example is switched on (client.ts), so this file only ever answers for an example that is "on".
import type * as T from "./types";

export const NA_RUN = "na-20261204T100500Z-mock01";
export const NA_OLDER_RUN = "na-20261203T150000Z-mock00";
export const naMockRunIds = { newest: NA_RUN, older: NA_OLDER_RUN } as const;

// A small seeded generator (mulberry32), so the same code gives the same map on every machine.
function rng(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

interface Group { key: string; fine: string | null; headline: string; label: number; issue: string; cx: number; cy: number; defeat: number }
// Ten tight groups under seven headline clusters. c1 splits in two, c4 in three; the rest are not split.
const GROUPS: Group[] = [
  { key: "c0", fine: null, headline: "c0", label: 0, issue: "Restarts on its own", cx: -720, cy: -420, defeat: 0.55 },
  { key: "c1a", fine: "c1a", headline: "c1", label: 1, issue: "Picture or audio freezes", cx: -300, cy: 560, defeat: 0.62 },
  { key: "c1b", fine: "c1b", headline: "c1", label: 1, issue: "Picture or audio freezes", cx: -120, cy: 700, defeat: 0.12 },
  { key: "c2", fine: null, headline: "c2", label: 2, issue: "Drops off the network", cx: 640, cy: -560, defeat: 0.35 },
  { key: "c3", fine: null, headline: "c3", label: 3, issue: "The app cannot find the device", cx: 820, cy: 120, defeat: 0.45 },
  { key: "c4a", fine: "c4a", headline: "c4", label: 4, issue: "Will not power on", cx: -820, cy: 160, defeat: 0.7 },
  { key: "c4b", fine: "c4b", headline: "c4", label: 4, issue: "Will not power on", cx: -660, cy: 330, defeat: 0.4 },
  { key: "c4c", fine: "c4c", headline: "c4", label: 4, issue: "Will not power on", cx: -930, cy: 330, defeat: 0.08 },
  { key: "c5", fine: null, headline: "c5", label: 5, issue: "A setup question", cx: 260, cy: 80, defeat: 0.05 },
  { key: "c6", fine: null, headline: "c6", label: 6, issue: "Arrived damaged", cx: 560, cy: 700, defeat: 0.25 },
];
const PER_GROUP = 19;
const NOISE = 10;
const NOISE_ISSUES = ["A part is missing", "A setup question", "Restarts on its own", "Arrived damaged"];

function buildPoints(): T.NaMapPoint[] {
  const r = rng(20261204);
  const points: T.NaMapPoint[] = [];
  let n = 0;
  const id = () => `conv-${String(++n).padStart(4, "0")}`;
  const jitter = () => (r() + r() + r() - 1.5) * 16; // tight: most points land within a few units of the centre
  for (const g of GROUPS) {
    for (let i = 0; i < PER_GROUP; i++) {
      const defeat = r() < g.defeat;
      const roll = r();
      const outcome: T.NaOutcome = defeat ? (roll < 0.5 ? "asked_for_person" : "handed_off") : roll < 0.9 ? "resolved" : "abandoned";
      const s = r();
      points.push({
        conversation_id: id(), x: Math.round((g.cx + jitter()) * 10) / 10, y: Math.round((g.cy + jitter()) * 10) / 10,
        cluster: g.label, cluster_key: g.headline, fine_cluster_key: g.fine, outcome, defeat, issue: g.issue,
        split: s < 0.1 ? "holdout" : s < 0.25 ? "test" : "train", turns: 2 + Math.floor(r() * 4),
        quality: Math.round(defeat ? 15 + r() * 30 : 55 + r() * 40),
      });
    }
  }
  for (let i = 0; i < NOISE; i++) {
    const defeat = r() < 0.3;
    points.push({
      conversation_id: id(), x: Math.round((r() * 1800 - 900) * 10) / 10, y: Math.round((r() * 1800 - 900) * 10) / 10,
      cluster: -1, cluster_key: null, fine_cluster_key: null, outcome: defeat ? "handed_off" : "resolved", defeat,
      issue: NOISE_ISSUES[i % NOISE_ISSUES.length], split: i % 2 === 0 ? "test" : "train", turns: 3,
      quality: defeat ? 30 : 70,
    });
  }
  // One held-out conversation the agent lost and the model would not: the screen opens on it.
  const star = points[5];
  Object.assign(star, { split: "holdout", defeat: true, outcome: "asked_for_person", quality: 22, turns: 4 });
  return points;
}

export const mockNaPoints: T.NaMapPoint[] = buildPoints();
const num = (id: string) => parseInt(id.replace(/\D/g, ""), 10);

// ---- The tree: a root, seven headline clusters, and finer clusters under two of them -----------------------------------
function node(key: string, parent: string | null, level: 0 | 1 | 2, members: T.NaMapPoint[], extra: Partial<T.NaTreeNode>): T.NaTreeNode {
  const size = members.length;
  const mean = (f: (p: T.NaMapPoint) => number) => members.reduce((a, p) => a + f(p), 0) / Math.max(1, size);
  const issues = new Map<string, number>();
  for (const p of members) issues.set(p.issue, (issues.get(p.issue) ?? 0) + 1);
  const top = [...issues.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1))[0]?.[0] ?? "";
  const defeatRate = Math.round(mean((p) => (p.defeat ? 1 : 0)) * 1000) / 1000;
  return {
    cluster_key: key, parent_key: parent, level, size, headline: false, label: null, name: "All", defeat_rate: defeatRate,
    mean_quality: Math.round(mean((p) => p.quality)), top_issue: top,
    summary: `${size} conversations about "${top.toLowerCase()}". ${Math.round(defeatRate * 100)}% ended in defeat.`,
    x: Math.round(mean((p) => p.x)), y: Math.round(mean((p) => p.y)), ...extra,
  };
}

function buildTree(): T.NaTreeNode[] {
  const nodes: T.NaTreeNode[] = [node("root", null, 0, mockNaPoints, {})];
  const heads = [...new Set(GROUPS.map((g) => g.headline))];
  for (const h of heads) {
    const label = GROUPS.find((g) => g.headline === h)!.label;
    nodes.push(node(h, "root", 1, mockNaPoints.filter((p) => p.cluster_key === h), { headline: true, label, name: `Cluster ${label}` }));
    // Finer clusters as the server names them: "Cluster N.k", k from 1, the largest first.
    const finer = GROUPS.filter((x) => x.headline === h && x.fine)
      .map((g) => node(g.fine!, h, 2, mockNaPoints.filter((p) => p.fine_cluster_key === g.fine), { label }))
      .sort((a, b) => b.size - a.size || (a.cluster_key < b.cluster_key ? -1 : 1));
    finer.forEach((f, i) => nodes.push({ ...f, name: `Cluster ${label}.${i + 1}` }));
  }
  return nodes;
}
export const mockNaTree: T.NaTreeNode[] = buildTree();

// ---- Conversations: a logged path for every one, a replayed path for test and held-out ones -------------------------------
const ACT = {
  ask: { id: "act-ask", name: "Ask a clarifying question" },
  lookup: { id: "act-lookup", name: "Look up the device" },
  restart: { id: "act-restart", name: "Offer the restart article" },
  firmware: { id: "act-firmware", name: "Advise a firmware update" },
  reset: { id: "act-reset", name: "Walk through a factory reset" },
  handoff: { id: "act-handoff", name: "Hand off to a person" },
  confirm: { id: "act-confirm", name: "Confirm resolved" },
};
const PRODUCTS = [
  { product: "Halo Soundbar", family: "Audio" }, { product: "Orbit Hub", family: "Home hub" }, { product: "Lumen Display", family: "Display" },
];

function loggedActions(p: T.NaMapPoint): { act: { id: string; name: string }; reaction: T.NaReaction }[] {
  const closes = p.outcome === "resolved" || p.outcome === "handed_off"; // these end on an action of their own
  const body = [ACT.ask, ACT.lookup, ACT.restart, ACT.reset].slice(0, Math.max(1, p.turns - (closes ? 1 : 0)));
  const steps = body.map((act) => ({ act, reaction: "neutral" as T.NaReaction }));
  if (p.outcome === "resolved") steps.push({ act: ACT.confirm, reaction: "helped" });
  else if (p.outcome === "handed_off") steps.push({ act: ACT.handoff, reaction: "unhelpful" });
  else steps[steps.length - 1].reaction = "unhelpful"; // the customer asked for a person, or left, after this turn
  return steps;
}

function recommendationsAt(p: T.NaMapPoint, index: number): T.NaRecommendation[] {
  if (p.split === "train") return [];
  const pool = p.defeat ? [ACT.firmware, ACT.lookup, ACT.confirm, ACT.restart] : [ACT.confirm, ACT.lookup, ACT.restart, ACT.firmware];
  const order = [...pool.slice(index % 2), ...pool.slice(0, index % 2)].slice(0, 3);
  return order.map((a, i) => ({ action_id: a.id, name: a.name, score: Math.round((0.62 - i * 0.17 - index * 0.02) * 100) / 100, rank: i + 1 }));
}

// The model's replay: resolved for most conversations the agent lost; a few stay lost.
function replayOf(p: T.NaMapPoint): T.NaReplay | null {
  if (p.split === "train") return null;
  const stillLost = p.defeat && num(p.conversation_id) % 4 === 0;
  const outcome: T.NaOutcome = p.defeat ? (stillLost ? "handed_off" : "resolved") : p.outcome;
  const steps: { act: { id: string; name: string }; reaction: string }[] = outcome === "handed_off"
    ? [{ act: ACT.ask, reaction: "neutral" }, { act: ACT.lookup, reaction: "neutral" }, { act: ACT.handoff, reaction: "unhelpful" }]
    : outcome === "abandoned"
      ? [{ act: ACT.ask, reaction: "neutral" }, { act: ACT.restart, reaction: "unhelpful" }]
      : [{ act: ACT.ask, reaction: "neutral" }, { act: ACT.lookup, reaction: "neutral" },
         { act: p.defeat ? ACT.firmware : ACT.restart, reaction: "helped" }, { act: ACT.confirm, reaction: "helped" }];
  return {
    outcome, defeat: outcome === "handed_off" || outcome === "asked_for_person",
    quality: outcome === "resolved" ? 82 : 30,
    steps: steps.map((s, i) => ({ index: i + 1, action_id: s.act.id, action_name: s.act.name, reaction: s.reaction })),
  };
}

function conversationRows(split: string): T.NaConversationRow[] {
  return mockNaPoints.filter((p) => p.split === split).map((p) => {
    const rep = replayOf(p);
    return {
      conversation_id: p.conversation_id, issue: p.issue, outcome: p.outcome, defeat: p.defeat, cluster: p.cluster,
      replay_outcome: rep?.outcome ?? null, replay_defeat: rep?.defeat ?? null,
    };
  });
}

function conversationDetail(id: string): T.NaConversationDetail | null {
  const p = mockNaPoints.find((x) => x.conversation_id === id);
  if (!p) return null;
  const logged: T.NaLoggedTurn[] = loggedActions(p).map((s, i) => ({
    index: i + 1, turn_id: `${id}-t${i + 1}`, action_id: s.act.id, action_name: s.act.name, reaction: s.reaction,
    recommendations: recommendationsAt(p, i),
  }));
  const replay = replayOf(p);
  const product = PRODUCTS[num(id) % PRODUCTS.length];
  return {
    conversation_id: id, issue_reported: p.issue, issue_detected: p.issue,
    device: num(id) % 7 === 0 ? null : { ...product, firmware: `2.${num(id) % 5}.${num(id) % 3}` },
    split: p.split, outcome: p.outcome, defeat: p.defeat, quality: p.quality, logged,
    logged_path: logged.map((l) => l.action_name).join(" > "),
    replay, replay_path: replay ? replay.steps.map((s) => s.action_name).join(" > ") : null,
  };
}

// ---- Runs, the review and the push ---------------------------------------------------------------------------------------
// The server's eleven steps, in its order, with its count keys and notes; the push waits for a person, so it is pending.
const NA_STEPS = ["pull", "frames", "embed", "map", "dataset", "train", "evaluate", "recommend", "stage", "review", "push"] as const;
const N = mockNaPoints.length;
const TRAIN = mockNaPoints.filter((p) => p.split === "train");
const REPLAYED = mockNaPoints.filter((p) => p.split !== "train");
const turnsOf = (ps: T.NaMapPoint[]) => ps.reduce((a, p) => a + p.turns, 0);
const LOSS = Array.from({ length: 40 }, (_, i) => (0.16 * Math.exp(-i / 18) + 0.06).toFixed(4)).join(" ");

function naSteps(): Record<string, { counts: Record<string, number>; note?: string }> {
  const plan = mockNaPlan();
  const total = (entity: string) => plan.find((e) => e.entity === entity)?.total ?? 0;
  const tree = mockNaTree.length;
  return {
    pull: { counts: { nodes: N * 6, relationships: N * 15, constraints: 0 }, note: "route relate, 4.1s" },
    frames: { counts: { Customer: 120, Action: 7, Conversation: N, Turn: turnsOf(mockNaPoints), HAS_TURN: turnsOf(mockNaPoints), TOOK: turnsOf(mockNaPoints) } },
    embed: { counts: { nodes: N * 5, dim: 64 }, note: "Node2Vec over the whole conversation graph made homogeneous, seeded" },
    map: {
      counts: { conversations: N, clusters: mockNaTree.filter((n) => n.level === 1).length, noise: NOISE, staged: 3 * N + 2 * tree - 1, tree_nodes: tree },
      note: "vector of 96: n2v_actions=0.5, s_order=1, s_detected=2, s_stated=2; closing turn dropped",
    },
    dataset: {
      counts: { decision_points: turnsOf(TRAIN), conversations: TRAIN.length, nodes: N * 5, edges: N * 24 },
      note: "training conversations only; the training graph holds no test or holdout conversation",
    },
    train: { counts: { epochs: 40, decision_points: turnsOf(TRAIN), milliseconds: 41250, mlp_milliseconds: 18400 }, note: `loss per epoch: ${LOSS}` },
    evaluate: {
      counts: { test: REPLAYED.filter((p) => p.split === "test").length, holdout: REPLAYED.filter((p) => p.split === "holdout").length,
                policies: 6, replay_steps: total("ReplayStep") },
      note: "replayed in the simulator",
    },
    recommend: { counts: { recommendations: total("(Turn)-[:RECOMMENDED]->(Action)"), turns: turnsOf(REPLAYED), replay_steps: total("ReplayStep") } },
    stage: {
      counts: {
        conversation_map: total("Conversation"), conversation_next_action: N, cluster: total("MapCluster"), replay_step: total("ReplayStep"),
        cluster_split: total("(MapCluster)-[:SPLITS_INTO]->(MapCluster)"), cluster_member: total("(MapCluster)-[:HAS_MEMBER]->(Conversation)"),
        replay_has_step: total("(Conversation)-[:HAS_REPLAY_STEP]->(ReplayStep)"), replay_next: total("(ReplayStep)-[:REPLAY_NEXT]->(ReplayStep)"),
        replay_chose: total("(ReplayStep)-[:REPLAY_CHOSE]->(Action)"), recommendation: total("(Turn)-[:RECOMMENDED]->(Action)"),
      },
      note: `last staged: conversation_next_action (${N} rows)`,
    },
    review: { counts: { entities: plan.length, rows: plan.reduce((a, e) => a + e.total, 0), missing_on_master: 0, conflicts: 0 } },
  };
}
const T0 = Date.parse("2026-12-04T10:05:00Z");

function manifest(id: string): T.RunManifest {
  const base = id === NA_OLDER_RUN ? T0 - 19 * 3600_000 : T0;
  const done = naSteps();
  return {
    run_id: id, recipe_hash: "na0001", created_at: new Date(base).toISOString(), finished_at: new Date(base + 52_000).toISOString(),
    status: "done", routes: { pull: "relate" }, fallbacks: [], push: [], counts: {}, push_requested_at: null,
    steps: NA_STEPS.map((name, i): T.Step => (name === "push" ? { name, status: "pending", counts: {} } : {
      name, status: "done", started_at: new Date(base + i * 4700).toISOString(),
      finished_at: new Date(base + i * 4700 + 3900).toISOString(), counts: done[name].counts, note: done[name].note ?? null,
    })),
  };
}

const plan = (entity: string, kind: string, total: number): T.PushEntity =>
  ({ entity, kind, total, created: total, updated: 0, skipped: 0, batches: 1, landed: false });

export function mockNaPlan(): T.PushEntity[] {
  const clusters = mockNaTree.length; // every tree node, the root "All" too, as the server stages them
  const split = mockNaTree.filter((n) => n.level === 2).length;
  const replayed = mockNaPoints.filter((p) => p.split !== "train").length;
  return [
    plan("NextActionRun", "node", 1), plan("Conversation", "node", mockNaPoints.length),
    plan("MapCluster", "node", clusters), plan("ReplayStep", "node", replayed * 4),
    plan("(MapCluster)-[:SPLITS_INTO]->(MapCluster)", "relationship", split),
    plan("(MapCluster)-[:HAS_MEMBER]->(Conversation)", "relationship", mockNaPoints.filter((p) => p.cluster >= 0).length),
    plan("(Turn)-[:RECOMMENDED]->(Action)", "relationship", replayed * 3),
    plan("(Conversation)-[:HAS_REPLAY_STEP]->(ReplayStep)", "relationship", replayed * 4),
    plan("(ReplayStep)-[:REPLAY_NEXT]->(ReplayStep)", "relationship", replayed * 3),
    plan("(ReplayStep)-[:REPLAY_CHOSE]->(Action)", "relationship", replayed * 4),
  ];
}

function review(id: string): T.NextActionReview {
  const p = mockNaPlan();
  return {
    run_id: id, plan: p, staged: Object.fromEntries(p.map((e) => [e.entity, e.total])), missing_on_master: {},
    plan_text: p.map((e) => `${e.kind === "node" ? "node" : "relationship"} ${e.entity}: ${e.total} planned`).join("\n"),
    push_requested_at: null,
  };
}

function pushed(id: string): T.PushResult {
  return {
    run_id: id, pushed: true, resumed: false, waiting_for_person: false,
    entities: mockNaPlan().map((e) => ({ ...e, landed: true, batches: 1 })),
    message: "Everything landed on the master graph. Nothing was deleted.",
  };
}

export async function mockNextActionAnswer(method: string, path: string, body?: unknown): Promise<unknown> {
  const [p, query = ""] = path.split("?");
  if (method === "POST" && p === "/api/next-action/slice/estimate") {
    const req = (body as T.NaSliceRequest | undefined) ?? { mode: "schema" };
    const mode = req.mode ?? "schema";
    const isSearch = mode === "search";
    const filtered = isSearch && req.text
      ? mockNaPoints.filter((pt) => pt.defeat || pt.issue.toLowerCase().includes(req.text!.toLowerCase().split(/\s+/)[0] ?? ""))
      : req.outcome === "defeat"
        ? mockNaPoints.filter((pt) => pt.defeat)
        : req.outcome === "resolved"
          ? mockNaPoints.filter((pt) => pt.outcome === "resolved")
          : mockNaPoints;
    const convs = filtered.length;
    const nodes = isSearch ? convs * 6 : convs * 7;
    const rels = isSearch ? convs * 12 : convs * 14;
    return {
      mode,
      conversations: convs,
      nodes,
      relationships: rels,
      memory_bytes: Math.round((nodes * 320 + rels * 96)),
      over_cap: nodes > 200_000,
      cap: 200_000,
      hops: isSearch ? (req.hops ?? 1) : null,
      hits: filtered.slice(0, 8).map((pt, i) => ({
        conversation_id: pt.conversation_id,
        issue: pt.issue,
        device: `${PRODUCTS[i % PRODUCTS.length].product} · ${PRODUCTS[i % PRODUCTS.length].family}`,
        outcome: pt.outcome,
        rrf: isSearch ? Number((0.034 - i * 0.0021).toFixed(4)) : null,
        found_by: isSearch ? (i % 3 === 2 ? ["vector"] : ["vector", "fulltext"]) : [],
      })),
      note: isSearch
        ? `Matched ${convs} conversations with ${req.hops ?? 1}-hop context.`
        : `Matched ${convs} conversations across ${(req.labels?.length ?? 9)} labels.`,
    } satisfies T.NaSliceEstimate;
  }
  if (method === "GET" && p === "/api/next-action/runs") {
    const summary = (id: string): T.NextActionRunSummary => {
      const m = manifest(id);
      return { run_id: id, status: "done", created_at: m.created_at, finished_at: m.finished_at ?? null, steps_done: 7, steps_total: 7 };
    };
    return { runs: [summary(NA_RUN), summary(NA_OLDER_RUN)] } satisfies T.NextActionRunsList;
  }
  if (method === "POST" && p === "/api/next-action/runs") return { run_id: NA_RUN, status: "done" } satisfies T.NextActionRunStarted;
  const m = /^\/api\/next-action\/runs\/([^/]+)(?:\/(.*))?$/.exec(p);
  if (m) {
    const id = decodeURIComponent(m[1]);
    const rest = m[2] ?? "";
    if (id !== NA_RUN && id !== NA_OLDER_RUN) throw new Error(`no mock for ${method} ${p}`);
    if (method === "GET" && rest === "") return manifest(id);
    if (method === "GET" && rest === "map/points") return { run_id: id, points: mockNaPoints } satisfies T.NaMapPoints;
    if (method === "GET" && rest === "map/tree") return { run_id: id, nodes: mockNaTree } satisfies T.NaMapTree;
    if (method === "GET" && rest === "conversations") {
      const split = new URLSearchParams(query).get("split") ?? "test";
      return { run_id: id, conversations: conversationRows(split) } satisfies T.NaConversations;
    }
    const c = /^conversations\/(.+)$/.exec(rest);
    if (method === "GET" && c) {
      const detail = conversationDetail(decodeURIComponent(c[1]));
      if (!detail) throw new Error(`no mock for ${method} ${p}`);
      return detail;
    }
    if (method === "GET" && rest === "review") return review(id);
    if (method === "POST" && rest === "push") {
      if ((body as { confirm?: boolean } | undefined)?.confirm !== true) throw new Error("The push needs confirm true.");
      return pushed(id);
    }
  }
  throw new Error(`no mock for ${method} ${p}`);
}
