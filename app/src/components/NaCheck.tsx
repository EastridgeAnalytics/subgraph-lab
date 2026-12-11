// "Check it in Neo4j": verification queries for Bloom / Aura Explore and Neo4j Browser.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { NaTreeNode } from "../api/types";
import { formatInt } from "./format";
import { childrenOf } from "./NaTree";
import { Button, Card } from "./ui";

/** The guide's queries, verbatim. */
export const CHECK_CYPHER = {
  tree: `MATCH (r:NextActionRun) WITH r ORDER BY r.finished_at DESC LIMIT 1
MATCH p = (:MapCluster {run_id: r.run_id, level: 0})-[:SPLITS_INTO*1..2]->(:MapCluster)
RETURN p`,
  cluster: `MATCH (r:NextActionRun) WITH r ORDER BY r.finished_at DESC LIMIT 1
MATCH p = (:MapCluster {run_id: r.run_id, name: $name})-[:SPLITS_INTO*0..1]->(:MapCluster)-[:HAS_MEMBER]->(:Conversation)
RETURN p`,
  map: `MATCH (c:Conversation) WHERE c.map_x IS NOT NULL
RETURN c`,
  conversation: `MATCH (c:Conversation {conversation_id: $id})
OPTIONAL MATCH logged = (c)-[:HAS_TURN]->(:Turn)-[:TOOK]->(:Action)
OPTIONAL MATCH replayed = (c)-[:HAS_REPLAY_STEP]->(:ReplayStep)-[:REPLAY_CHOSE]->(:Action)
RETURN c, logged, replayed`,
  counts: `MATCH (r:NextActionRun) WITH r ORDER BY r.finished_at DESC LIMIT 1
CALL (r) { MATCH (m:MapCluster {run_id: r.run_id}) RETURN count(m) AS clusters }
CALL (r) { MATCH (s:ReplayStep {run_id: r.run_id}) RETURN count(s) AS replay_steps }
CALL (r) { MATCH ()-[x:RECOMMENDED {next_action_run_id: r.run_id}]->() RETURN count(x) AS recommendations }
CALL (r) { MATCH (v:Conversation {map_run_id: r.run_id}) RETURN count(v) AS mapped }
RETURN r.run_id AS run, clusters, replay_steps, recommendations, mapped`,
} as const;

const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${n === 1 ? one : many}`;
const joinAnd = (parts: string[]) => (parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`);

function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-[#edf1f7] px-1.5 py-0.5 font-mono text-[0.85em] text-[#08223b]">{children}</code>;
}

function CopyButton({ text, what }: { text: string; what: string }) {
  const [copy, setCopy] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>();
  useEffect(() => () => clearTimeout(timer.current), []);
  const onCopy = async () => {
    clearTimeout(timer.current);
    try { await navigator.clipboard.writeText(text); setCopy("copied"); } catch { setCopy("failed"); }
    timer.current = setTimeout(() => setCopy("idle"), 2000);
  };
  return (
    <div className="flex items-center gap-3">
      <span role="status" className={copy === "failed" ? "text-sm text-[#526277]" : "sr-only"}>
        {copy === "copied" ? "Copied to the clipboard." : copy === "failed" ? "Could not copy. Select the text and copy it." : ""}
      </span>
      <Button size="sm" onClick={onCopy}>{copy === "copied" ? "Copied" : "Copy"}<span className="sr-only"> {what}</span></Button>
    </div>
  );
}

function Query({ name, cypher, children }: { name: string; cypher: string; children: ReactNode }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id} className="min-w-0 space-y-2 rounded-xl border border-[#e2e8f0] bg-white p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={id} className="text-sm font-semibold text-[#08223b]">{name}</h3>
        <CopyButton text={cypher} what={name} />
      </div>
      <pre tabIndex={0} aria-label={`Cypher for ${name}`}
        className="overflow-x-auto rounded-lg bg-[#0b1826] p-3 font-mono text-xs leading-relaxed text-slate-100 focus-visible:outline-2 focus-visible:outline-[#08223b]">
        <code className="language-cypher">{cypher}</code>
      </pre>
      <p className="text-[13px] text-[#526277]">{children}</p>
    </div>
  );
}

export function treeShape(nodes: NaTreeNode[] | null) {
  if (!nodes || nodes.length === 0) return null;
  const kids = childrenOf(nodes);
  const root = (kids.get(null) ?? []).find((n) => n.level === 0) ?? null;
  const headlines = root ? (kids.get(root.cluster_key) ?? []).filter((n) => n.level === 1) : nodes.filter((n) => n.level === 1);
  const finer = nodes.filter((n) => n.level === 2 && n.parent_key !== root?.cluster_key).length;
  const noise = nodes.filter((n) => n.level === 2 && root !== null && n.parent_key === root.cluster_key).length;
  return { headline: headlines.length, finer, noise, worst: headlines[0] ?? null };
}

export function expectedCounts(stage: Record<string, number> | null): string | null {
  if (!stage) return null;
  const has = (k: string) => typeof stage[k] === "number";
  const parts = [
    has("cluster") && plural(stage.cluster, "cluster"),
    has("replay_step") && plural(stage.replay_step, "replayed step"),
    has("recommendation") && plural(stage.recommendation, "recommendation"),
    has("conversation_map") && `${plural(stage.conversation_map, "conversation")} mapped`,
  ].filter((p): p is string => typeof p === "string");
  return parts.length ? `Expect ${joinAnd(parts)}.` : null;
}

export function NaCheck({ runId, pushed, tree, stage, conversationId }: {
  runId: string;
  pushed: boolean;
  tree: NaTreeNode[] | null;
  stage: Record<string, number> | null;
  conversationId: string | null;
}) {
  const shape = treeShape(tree);
  const counts = expectedCounts(stage);
  const clusters = <strong className="font-semibold text-[#08223b]">The clusters</strong>;
  return (
    <Card title="Check it in Neo4j" tone="surface">
      <div className="space-y-1.5 text-sm text-[#526277]">
        <p className="font-semibold text-[#08223b]">{pushed ? "This run is in Neo4j. Check it:" : "After you push, check the results in Neo4j:"}</p>
        <p>In Bloom (Explore in the Aura console, or Neo4j Desktop) or Neo4j Browser.</p>
        <p>
          Set captions: <Code>MapCluster</Code> by <Code>name</Code>, <Code>Conversation</Code> by <Code>conversation_id</Code>,{" "}
          <Code>Action</Code> by <Code>name</Code>, <Code>ReplayStep</Code> by <Code>index</Code>, <Code>Turn</Code> by <Code>reaction</Code>.
        </p>
      </div>
      <ol aria-label="The four checks" className="space-y-3">
        <li>
          <Query name={'"cluster tree"'} cypher={CHECK_CYPHER.tree}>
            Choose the hierarchical layout. One node, All, with{" "}
            {shape
              ? <>{plural(shape.headline, "cluster")}{shape.noise > 0 && <> and {plural(shape.noise, "noise cluster")}</>} under it and {plural(shape.finer, "smaller group")} under those</>
              : "the clusters under it and their smaller groups under those"}
            : the same tree as {clusters} above.
          </Query>
        </li>
        <li>
          <Query name={'"cluster $name"'} cypher={CHECK_CYPHER.cluster}>
            {shape?.worst
              ? <>Try <Code>{shape.worst.name}</Code> (the worst cluster above). Bloom should show {plural(shape.worst.size, "conversation")}, the same as its row.</>
              : <>Try a cluster's name from {clusters} above. Bloom should show as many conversations as its row.</>}
          </Query>
        </li>
        <li>
          <Query name={'"the map"'} cypher={CHECK_CYPHER.map}>
            Select all, then Layout, Coordinate layout, x <Code>map_x</Code>, y <Code>map_y</Code>. The picture should match{" "}
            <strong className="font-semibold text-[#08223b]">The map</strong> above, the same way up.
          </Query>
        </li>
        <li>
          <Query name={'"conversation $id"'} cypher={CHECK_CYPHER.conversation}>
            {conversationId
              ? <>Try <Code>{conversationId}</Code> (the conversation open above).</>
              : <>Try a conversation id from <strong className="font-semibold text-[#08223b]">One conversation</strong> above.</>}
            {" "}Its logged turns should match the left column and its replayed steps the right.
          </Query>
        </li>
      </ol>
      <Query name="The counts" cypher={CHECK_CYPHER.counts}>
        In Neo4j Browser, one query totals what the newest run wrote.{counts && <> {counts}</>}
      </Query>
      <p className="text-xs text-[#526277]">
        To take the run back out: <Code>python -m lab.packs.next_action retract {runId} --confirm</Code>.
      </p>
    </Card>
  );
}
