// Results (pages 04, 05 and 06): Eastridge Atlas investigation view for accounts and communities.
// Inline reviewer identity, clean sorted tables, and 2-column investigation layout for an open community
// (Midnight Navy CommunityGraph with Bridgr ribbon beside Verified Summary + Score Parts + Evidence).
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { AccountRow, CommunityRow, Disposition, DispositionRequest, ModelsList } from "../api/types";
import { CommunityGraph } from "../components/CommunityGraph";
import { DataTable, type DataColumn } from "../components/DataTable";
import { DispositionButtons, decisionLabel } from "../components/DispositionButtons";
import { EvidenceView } from "../components/EvidenceView";
import { errorMessage, formatInt } from "../components/format";
import { NoRunNotice, PickedNotice, useRunRef } from "../components/RunRef";
import { formatScore, keyStart, shortKey, startOf } from "../components/score";
import { ScoreParts, type Combine } from "../components/ScoreParts";
import { SourceBadge, SummaryBlock } from "../components/SummaryBlock";
import { Button, Card, Notice, Page, Stat, Tabs, type TabDef } from "../components/ui";
import { useLoad } from "../components/useLoad";
import { useStoredText } from "../components/useStoredText";

const REVIEWER_KEY = "subgraph-lab.reviewer";
const PAGE = 100;
const COMMUNITY_KEY = /^[A-Za-z0-9][A-Za-z0-9_-]*$/;
const TABS: TabDef[] = [{ id: "accounts", label: "Accounts" }, { id: "communities", label: "Communities" }];
const linkClass = "font-semibold text-[#08223b] underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]";

const plural = (n: number, one: string, many = `${one}s`) => `${formatInt(n)} ${n === 1 ? one : many}`;
const score = (n: number | null | undefined) => (n == null ? "none" : formatScore(n));

type Kind = DispositionRequest["kind"];
interface Made { disposition: Disposition; by: string; staged: boolean }

function useDecisions(runId: string | null, reviewer: string) {
  const [made, setMade] = useState<Record<string, Made>>({});
  const [saving, setSaving] = useState<Record<string, true>>({});
  const [failed, setFailed] = useState<Record<string, string>>({});
  const inFlight = useRef(new Set<string>());

  const at = (kind: Kind, key: string) => `${runId}|${kind}|${key}`;
  const drop = <T,>(from: Record<string, T>, k: string) => Object.fromEntries(Object.entries(from).filter(([x]) => x !== k));

  const decide = async (kind: Kind, key: string, disposition: Disposition) => {
    const by = reviewer.trim();
    const k = at(kind, key);
    if (!runId || !by || inFlight.current.has(k)) return;
    inFlight.current.add(k);
    setSaving((s) => ({ ...s, [k]: true }));
    setFailed((f) => drop(f, k));
    try {
      const result = await api.disposition(runId, { kind, key, disposition, by });
      if (result.ok) setMade((m) => ({ ...m, [k]: { disposition, by, staged: result.staged } }));
      else setFailed((f) => ({ ...f, [k]: "the lab did not accept the decision" }));
    } catch (e) {
      setFailed((f) => ({ ...f, [k]: errorMessage(e) }));
    } finally {
      inFlight.current.delete(k);
      setSaving((s) => drop(s, k));
    }
  };

  const control = (kind: Kind, key: string, subject: string, loaded?: Disposition | null): ReactNode => {
    const k = at(kind, key);
    const m = made[k];
    return (
      <DispositionButtons subject={subject} value={m?.disposition ?? loaded ?? null} by={m?.by ?? null} staged={m ? m.staged : true}
        saving={Boolean(saving[k])} error={failed[k] ?? null} onChoose={(d) => decide(kind, key, d)}
        disabledReason={reviewer.trim() ? null : "Add your name above to record a decision."} />
    );
  };
  return control;
}

function ScoreCell({ value, children }: { value: number; children?: ReactNode }) {
  return (
    <div className="min-w-28">
      <div className="flex items-center gap-2">
        <p className="font-semibold tabular-nums text-[#08223b]">{formatScore(value)}</p>
        <div aria-hidden="true" className="h-1.5 flex-1 rounded-full bg-[#e2e8f0]">
          <div className="h-full rounded-full bg-[#dc2626]" style={{ width: `${Math.round(Math.min(1, Math.max(0, value)) * 100)}%` }} />
        </div>
      </div>
      {children}
    </div>
  );
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

function communityWeights(models: ModelsList | null): Record<string, number> | null {
  const community = models && isObject(models.policy.community) ? models.policy.community : null;
  const w = community && isObject(community.weights) ? community.weights : null;
  if (!w) return null;
  const numbers = Object.entries(w).filter((e): e is [string, number] => typeof e[1] === "number");
  return numbers.length > 0 ? Object.fromEntries(numbers) : null;
}

function communityCombine(models: ModelsList | null): Combine | null {
  if (!models) return null;
  const community = isObject(models.policy.community) ? models.policy.community : null;
  return community?.combine === "noisy_or" ? "noisy_or" : "weighted_mean";
}

const PARTS_NOTE: Record<Combine, string> = {
  noisy_or: "Each part runs from 0 to 1. A part that is absent changes nothing; each part alone can raise the score up to its weight.",
  weighted_mean: "Each part runs from 0 to 1. The score is their weighted mean.",
};

function LoadProblem({ title, text, onRetry, extra }: { title: string; text: string; onRetry: () => void; extra?: ReactNode }) {
  return (
    <Notice kind="error" title={title}>
      <p>{text}</p>
      <div className="mt-3 flex flex-wrap gap-2"><Button size="sm" onClick={onRetry}>Try again</Button>{extra}</div>
    </Notice>
  );
}

function usePageOffset(runId: string | null): [number, (offset: number) => void] {
  const [state, setState] = useState<{ run: string | null; at: number }>({ run: runId, at: 0 });
  return [state.run === runId ? state.at : 0, (at) => setState({ run: runId, at })];
}

function useKept<T>(data: T | null, scope: string): T | null {
  const last = useRef<{ scope: string; data: T } | null>(null);
  if (data !== null) last.current = { scope, data };
  return data ?? (last.current?.scope === scope ? last.current.data : null);
}

function ServerPager({ caption, noun, offset, shown, total, loading, onOffset }: {
  caption: string; noun: string; offset: number; shown: number; total: number; loading: boolean; onOffset: (offset: number) => void;
}) {
  if (total === 0) return null;
  const pages = Math.ceil(total / PAGE);
  const page = Math.floor(offset / PAGE) + 1;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-[#526277]">
      <p role="status">
        {loading ? `Loading page ${formatInt(page)}…`
          : shown === 0 ? `Nothing on this page: the list has ${formatInt(total)} ${noun}.`
          : `Showing ${formatInt(offset + 1)} to ${formatInt(offset + shown)} of ${formatInt(total)} ${noun}`}
      </p>
      {pages > 1 && (
        <nav aria-label={`Pages of ${caption}`} className="flex items-center gap-2">
          <Button size="sm" onClick={() => onOffset(Math.max(0, offset - PAGE))} disabled={offset === 0 || loading}>Previous</Button>
          <span className="tabular-nums">Page {formatInt(page)} of {formatInt(pages)}</span>
          <Button size="sm" onClick={() => onOffset(offset + PAGE)} disabled={offset + PAGE >= total || loading}>Next</Button>
        </nav>
      )}
    </div>
  );
}

// ---- ONE COMMUNITY (2-column Eastridge Atlas investigation workspace) ---------------------------------------
function CommunityView({ runId, communityKey, control, hrefFor, onBack, onReview, weights, combine }: {
  runId: string; communityKey: string; control: ReturnType<typeof useDecisions>; hrefFor: (key: string) => string;
  onBack: () => void; onReview: () => void; weights: Record<string, number> | null; combine: Combine | null;
}) {
  const { data, error, loading, reload } = useLoad(() => api.community(runId, communityKey), `community|${runId}|${communityKey}`);
  const heading = useRef<HTMLHeadingElement>(null);
  const loaded = data?.row.key;
  useEffect(() => { if (loaded) heading.current?.focus(); }, [loaded]);

  const back = <div><Button size="sm" onClick={onBack}>All communities</Button></div>;
  if (error) {
    return (
      <div className="space-y-4">
        {back}
        <LoadProblem title="This community did not load" text={error} onRetry={reload} />
      </div>
    );
  }
  if (!data || loading) return <div className="space-y-4">{back}<p role="status" className="text-sm text-[#526277]">Loading the community...</p></div>;

  const { row, evidence } = data;
  const subject = `community ${keyStart(row.key)}`;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="space-y-2.5">
          {back}
          <div className="flex flex-wrap items-center gap-3">
            <h2 ref={heading} tabIndex={-1} className="font-display text-2xl font-extrabold tracking-[-0.02em] text-[#08223b] focus:outline-none">
              Community <code className="break-all font-mono text-xl">{row.key}</code>
            </h2>
            <span className="rounded-full bg-[#fef2f2] px-3 py-1 text-xs font-bold text-[#dc2626] tabular-nums">
              Risk {formatScore(row.score)} · Rank #{formatInt(evidence.comparison.score_rank)} of {formatInt(evidence.comparison.communities_in_slice)}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <section aria-label="Your decision on this community">
            {control("community", row.key, subject, row.disposition)}
          </section>
          <Button variant="primary" onClick={onReview}>Review and push &rarr;</Button>
        </div>
      </div>

      {/* Primary 2-column investigation stage: Midnight Ring Graph beside Checked Summary & Score Breakdown */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(340px,450px)] lg:items-start">
        <div className="space-y-4">
          <section aria-label="Members and links" className="space-y-3">
            <h2 className="sr-only">Members and links</h2>
            <CommunityGraph key={row.key} nodes={data.nodes} edges={data.edges} memberCount={evidence.member_count} name={`Graph of community ${keyStart(row.key)}`} />
            <details className="rounded-xl border border-[#e2e8f0] bg-white">
              <summary className="cursor-pointer px-4 py-2.5 text-sm font-semibold text-[#08223b]">
                All {formatInt(evidence.member_count)} members, as keys
              </summary>
              <p className="break-all border-t border-[#e2e8f0] px-4 py-3 font-mono text-xs text-[#0b1826]">
                <code>{evidence.member_keys.join(", ")}</code>
              </p>
            </details>
          </section>
        </div>

        <div className="space-y-5">
          <Card title="Summary" description="Written from the evidence below and nothing else.">
            <SummaryBlock summary={data.summary} />
          </Card>

          <Card title="Score and its parts" tone="surface" description={combine ? PARTS_NOTE[combine] : "Each part runs from 0 to 1."}>
            <ScoreParts parts={data.score_parts} weights={weights} combine={combine} score={row.score} name="Parts of the community score" />
          </Card>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3">
        <Stat label="Risk score" value={formatScore(row.score)} accent="crimson" />
        <Stat label="Members" value={formatInt(row.size)} />
        <Stat label="Rank" value={`${formatInt(evidence.comparison.score_rank)} of ${formatInt(evidence.comparison.communities_in_slice)}`} hint="By score, in this slice" />
      </div>

      <Card title="Evidence" description="What the summary was written from: keys and totals, never names.">
        <EvidenceView evidence={evidence} />
      </Card>

      <Card title="Communities like this one" description="One hybrid search over the summaries and the community embeddings.">
        {data.similar.length === 0 ? (
          <p className="text-sm text-[#526277]">No similar communities came back. They need the summaries and embeddings indexed first.</p>
        ) : (
          <ul className="divide-y divide-[#e2e8f0]">
            {data.similar.map((s) => (
              <li key={s.key} className="space-y-1 py-3 first:pt-0 last:pb-0">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Link to={hrefFor(s.key)} className={linkClass}><code className="font-mono">{shortKey(s.key, 12)}</code></Link>
                  <span className="text-sm text-[#526277]">{plural(s.size, "member")}, risk score {formatScore(s.score)}</span>
                  {s.summary_source && <SourceBadge source={s.summary_source} />}
                  {s.disposition && <span className="text-sm font-semibold text-[#08223b]">{decisionLabel(s.disposition)}</span>}
                </div>
                <p className="text-sm text-[#526277]">{s.summary ? startOf(s.summary, 140) : "No summary."}</p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

// ---- MAIN SCREEN --------------------------------------------------------------------------------------------
export default function Results() {
  const navigate = useNavigate();
  const { runId, invalid, picked, withRun } = useRunRef();
  const [params, setParams] = useSearchParams();
  const [reviewer, setReviewer] = useStoredText(REVIEWER_KEY);
  const openKey = params.get("community");
  const [tab, setTab] = useState(openKey ? "communities" : "accounts");
  useEffect(() => { if (openKey) setTab("communities"); }, [openKey]);

  const [accountsAt, setAccountsAt] = usePageOffset(runId);
  const [communitiesAt, setCommunitiesAt] = usePageOffset(runId);
  const accounts = useLoad(runId ? () => api.accounts(runId, { limit: PAGE, offset: accountsAt }) : null, `accounts|${runId}|${accountsAt}`);
  const communities = useLoad(runId ? () => api.communities(runId, { limit: PAGE, offset: communitiesAt }) : null, `communities|${runId}|${communitiesAt}`);
  const accountsShown = useKept(accounts.data, `accounts|${runId}`);
  const communitiesShown = useKept(communities.data, `communities|${runId}`);
  const models = useLoad(runId ? () => api.models() : null, "models");
  const control = useDecisions(runId, reviewer);

  const listTop = useRef<HTMLParagraphElement>(null);
  const accountsTop = useRef<HTMLParagraphElement>(null);
  const wasOpen = useRef(false);
  const moved = useRef<"accounts" | "communities" | null>(null);
  useEffect(() => {
    if (wasOpen.current && !openKey) listTop.current?.focus();
    wasOpen.current = openKey !== null;
  }, [openKey]);
  useEffect(() => {
    if (moved.current === "accounts" && accounts.data) { accountsTop.current?.focus(); moved.current = null; }
  }, [accounts.data]);
  useEffect(() => {
    if (moved.current === "communities" && communities.data) { listTop.current?.focus(); moved.current = null; }
  }, [communities.data]);

  const purpose = "Check what the models found: accounts and communities, their scores and the reasons behind them. Mark each one confirmed, false positive or needs more.";
  if (!runId) return <Page title="Results" purpose={purpose}><NoRunNotice screen="/results" invalid={invalid} /></Page>;
  if (accounts.status === 404 || communities.status === 404) {
    return <Page title="Results" purpose={purpose}><NoRunNotice screen="/results" gone={runId} /></Page>;
  }

  const hrefFor = (key: string) => { const p = new URLSearchParams(params); p.set("community", key); return `?${p.toString()}`; };
  const close = () => setParams((p) => { const next = new URLSearchParams(p); next.delete("community"); return next; });
  const names: Record<string, string> = Object.fromEntries(
    (models.data?.models ?? []).flatMap((m) => (m.kind === "factor" && m.factor ? [[m.factor.id, m.factor.name]] : [])));
  const weights = communityWeights(models.data);
  const combine = communityCombine(models.data);

  const accountColumns: DataColumn<AccountRow>[] = [
    { key: "key", header: "Account", sortValue: (r) => r.key, render: (r) => <code className="font-mono font-semibold text-[#08223b]">{r.key}</code> },
    {
      key: "risk_score", header: "Risk score", firstSort: "desc", sortValue: (r) => r.risk_score,
      render: (r) => (
        <ScoreCell value={r.risk_score}>
          <p className="mt-1 text-xs text-[#526277]">model {score(r.risk_score_model)}, rules {score(r.risk_score_rules)}</p>
        </ScoreCell>
      ),
    },
    {
      key: "factors", header: "Factors that fired", firstSort: "desc", sortValue: (r) => r.factors.length,
      render: (r) => r.factors.length === 0 ? <span className="text-[#526277]">None fired</span> : (
        <ul className="space-y-0.5 text-xs">
          {r.factors.map((f) => (
            <li key={f.id} title={names[f.id]}>
              <code className="font-mono text-[#08223b]">{f.id}</code> <span className="text-[#526277]">score {formatScore(f.score)}, weight {formatScore(f.weight)}</span>
            </li>
          ))}
        </ul>
      ),
    },
    {
      key: "community", header: "Community", sortValue: (r) => r.community_key ?? null,
      render: (r) => r.community_key
        ? <Link to={hrefFor(r.community_key)} onClick={() => setTab("communities")} title={r.community_key} aria-label={`Open community ${r.community_key}`} className={linkClass}><code className="font-mono">{shortKey(r.community_key, 10)}</code></Link>
        : <span className="text-[#526277]">none</span>,
    },
    {
      key: "alert", header: "Alert", sortValue: (r) => r.alert_key ?? null,
      render: (r) => (r.alert_key ? <code className="whitespace-nowrap rounded-full bg-[#fef2f2] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#dc2626]">{r.alert_key}</code> : <span className="text-[#526277]">no alert</span>),
    },
    { key: "disposition", header: "Decision", render: (r) => control("account", r.key, r.key, r.disposition) },
  ];

  const communityColumns: DataColumn<CommunityRow>[] = [
    {
      key: "key", header: "Community", sortValue: (r) => r.key,
      render: (r) => <Link to={hrefFor(r.key)} className={linkClass} title={r.key} aria-label={`Open community ${r.key}`}><code className="font-mono">{shortKey(r.key, 12)}</code></Link>,
    },
    { key: "size", header: "Members", align: "right", firstSort: "desc", sortValue: (r) => r.size, render: (r) => <strong>{formatInt(r.size)}</strong> },
    { key: "score", header: "Risk score", firstSort: "desc", sortValue: (r) => r.score, render: (r) => <ScoreCell value={r.score} /> },
    {
      key: "summary", header: "Summary",
      render: (r) => r.summary ? (
        <div className="max-w-md space-y-1">
          <SourceBadge source={r.summary_source ?? "unknown"} />
          <p className="text-[#0b1826]">{startOf(r.summary)}</p>
        </div>
      ) : <span className="text-[#526277]">No summary</span>,
    },
    { key: "disposition", header: "Decision", render: (r) => control("community", r.key, `community ${keyStart(r.key)}`, r.disposition) },
  ];

  const firstPage = (set: (offset: number) => void) => <Button size="sm" onClick={() => set(0)}>Back to the first page</Button>;
  const goTo = (kind: "accounts" | "communities", set: (offset: number) => void) => (offset: number) => { moved.current = kind; set(offset); };

  return (
    <Page
      title="Results"
      purpose={purpose}
      actions={
        <div className="flex flex-wrap items-center gap-2.5">
          <label className="inline-flex items-center gap-2 rounded-xl border border-[#e2e8f0] bg-[#f5f7fa] px-3 py-1.5 text-[13px] text-[#526277]">
            <span className="font-medium">Your name</span>
            <input
              type="text"
              aria-label="Your name"
              autoComplete="name"
              placeholder="Add name to decide"
              value={reviewer}
              onChange={(e) => setReviewer(e.target.value)}
              className="w-40 rounded-md border border-[#cbd5e1] bg-white px-2.5 py-0.5 text-[13px] font-semibold text-[#08223b] focus:border-[#08223b] focus:outline-none"
            />
          </label>
          <Button size="sm" onClick={() => navigate(withRun("/timeline"))}>Timeline</Button>
          <Button variant="primary" size="sm" onClick={() => navigate(withRun("/review"))}>Review and push &rarr;</Button>
        </div>
      }
    >
      {picked && <PickedNotice screen="/results" runId={runId} />}

      {!reviewer.trim() && (
        <p className="text-xs text-[#526277]">
          Add your name in the top right to enable decision buttons. Every decision is staged and travels with the next{" "}
          <Link to={withRun("/review")} className={linkClass}>Review and push</Link>.
        </p>
      )}

      {models.error && (
        <Notice kind="warning" title="Factor names and policy weights did not load">
          {models.error}. The tables below still work, without factor names, and a community's score parts show without their weights.
        </Notice>
      )}

      <Tabs tabs={TABS} value={tab} label="Results" variant="pill" onChange={(t) => { setTab(t); if (t === "accounts" && openKey) close(); }}>
        <div hidden={tab !== "accounts"} className="space-y-4">
          {accounts.error ? <LoadProblem title="The accounts did not load" text={accounts.error} onRetry={accounts.reload}
              extra={accountsAt > 0 ? firstPage(setAccountsAt) : undefined} />
            : !accountsShown ? <p role="status" className="text-sm text-[#526277]">Loading the accounts...</p>
            : (
              <>
                <p ref={accountsTop} tabIndex={-1} className="text-sm text-[#526277] focus:outline-none">
                  {plural(accountsShown.total, "account")} scored, highest risk score first. Click a column heading to sort the page you are on.
                </p>
                <DataTable columns={accountColumns} rows={accountsShown.rows} rowKey={(r) => r.key} caption="Accounts and their risk scores"
                  noun="accounts" pageSize={PAGE} footer={false} initialSort={{ key: "risk_score", dir: "desc" }}
                  empty="No accounts were scored in this run yet." />
                <ServerPager caption="Accounts and their risk scores" noun="accounts" offset={accountsAt} shown={accountsShown.rows.length}
                  total={accountsShown.total} loading={accounts.loading} onOffset={goTo("accounts", setAccountsAt)} />
              </>
            )}
        </div>

        <div hidden={tab !== "communities"} className="space-y-4">
          <div hidden={openKey !== null} className="space-y-4">
            {communities.error ? <LoadProblem title="The communities did not load" text={communities.error} onRetry={communities.reload}
                extra={communitiesAt > 0 ? firstPage(setCommunitiesAt) : undefined} />
              : !communitiesShown ? <p role="status" className="text-sm text-[#526277]">Loading the communities...</p>
              : (
                <>
                  <p ref={listTop} tabIndex={-1} className="text-sm text-[#526277] focus:outline-none">
                    {plural(communitiesShown.total, "community", "communities")}, highest risk score first. Open one to see its members, the evidence and the summary.
                  </p>
                  <DataTable columns={communityColumns} rows={communitiesShown.rows} rowKey={(r) => r.key} caption="Communities and their risk scores"
                    noun="communities" pageSize={PAGE} footer={false} initialSort={{ key: "score", dir: "desc" }}
                    empty="No communities were found in this run yet." />
                  <ServerPager caption="Communities and their risk scores" noun="communities" offset={communitiesAt} shown={communitiesShown.rows.length}
                    total={communitiesShown.total} loading={communities.loading} onOffset={goTo("communities", setCommunitiesAt)} />
                </>
              )}
          </div>
          {openKey !== null && (COMMUNITY_KEY.test(openKey)
            ? <CommunityView runId={runId} communityKey={openKey} control={control} hrefFor={hrefFor} onBack={close}
                onReview={() => navigate(withRun("/review"))} weights={weights} combine={combine} />
            : (
              <div className="space-y-4">
                <div><Button size="sm" onClick={close}>All communities</Button></div>
                <Notice kind="warning" title="That is not a community key">The community in the address is not a key the lab makes. Pick one from the list.</Notice>
              </div>
            ))}
        </div>
      </Tabs>
    </Page>
  );
}
