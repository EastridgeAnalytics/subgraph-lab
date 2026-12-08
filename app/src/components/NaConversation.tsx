// One conversation, two paths side by side: what the agent did (each logged turn, with the model's top three at that
// turn as ranked chips) and what the model would do (the replayed steps). Each ends with how it ended and its quality.
// It shows what happened and does not score the model: the two paths speak for themselves.
import type { NaConversationDetail, NaLoggedTurn } from "../api/types";
import { outcomeText } from "./NaMap";
import { formatScore } from "./score";
import { cx } from "./ui";

const REACTION: Record<string, { text: string; dot: string }> = {
  helped: { text: "Helped", dot: "bg-emerald-600" },
  neutral: { text: "Neutral", dot: "bg-slate-400" },
  unhelpful: { text: "Unhelpful", dot: "bg-red-600" },
};

function Reaction({ value }: { value: string }) {
  const r = REACTION[value] ?? { text: value, dot: "bg-slate-400" };
  return (
    <span className="inline-flex items-center gap-1.5 text-sm text-slate-600">
      <span aria-hidden="true" className={cx("h-2 w-2 rounded-full", r.dot)} />{r.text}
    </span>
  );
}

const PILL: Record<string, string> = {
  resolved: "border-emerald-200 bg-emerald-50 text-emerald-900",
  handed_off: "border-amber-300 bg-amber-50 text-amber-900",
  asked_for_person: "border-red-200 bg-red-50 text-red-900",
  abandoned: "border-slate-300 bg-slate-50 text-slate-800",
};

export function EndingPill({ outcome, quality }: { outcome: string; quality: number }) {
  return (
    <p className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-3 text-sm text-slate-600">
      <span>Ended:</span>
      <span data-outcome={outcome} className={cx("rounded-full border px-2.5 py-0.5 text-xs font-medium", PILL[outcome] ?? PILL.abandoned)}>
        {outcomeText(outcome)}
      </span>
      <span>Quality <span className="font-medium text-slate-900">{Math.round(quality)}</span></span>
    </p>
  );
}

function Chips({ turn }: { turn: NaLoggedTurn }) {
  const recs = [...turn.recommendations].sort((a, b) => a.rank - b.rank).slice(0, 3);
  if (recs.length === 0) return null;
  const top = recs[0];
  return (
    <ol aria-label={`The model's top ${recs.length} at turn ${turn.index}`} className="mt-2 flex flex-wrap gap-1.5">
      {recs.map((r) => (
        <li key={r.action_id} data-top={r === top} title={`Score ${formatScore(r.score)}`}
          className={cx("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs",
            r === top ? "border-indigo-300 bg-indigo-50 font-medium text-indigo-900" : "border-slate-200 bg-white text-slate-700")}>
          <span className="tabular-nums text-slate-500">{r.rank}</span>{r.name}
          {r === top && <span className="rounded bg-indigo-600 px-1 text-[10px] uppercase tracking-wide text-white">Top pick</span>}
        </li>
      ))}
    </ol>
  );
}

export function NaConversationView({ detail }: { detail: NaConversationDetail }) {
  const anyChips = detail.logged.some((t) => t.recommendations.length > 0);
  const d = detail.device;
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-700">
        <span className="font-medium text-slate-900">{detail.conversation_id}</span>{" · "}
        Customer said: {detail.issue_reported}
        {detail.issue_detected !== detail.issue_reported && <> (read as: {detail.issue_detected})</>}
        {" · "}{d ? `${d.product}, ${d.family}, firmware ${d.firmware}` : "No device on record"}
      </p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <section aria-label="What the agent did" className="space-y-3 rounded-md border border-slate-200 p-4">
          <h3 className="text-sm font-semibold text-slate-900">What the agent did</h3>
          <ol aria-label="Logged turns" className="space-y-3">
            {detail.logged.map((t) => (
              <li key={t.turn_id} data-turn={t.index} className="text-sm">
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="font-medium text-slate-900">{t.index}. {t.action_name}</span>
                  <Reaction value={t.reaction} />
                </div>
                <Chips turn={t} />
              </li>
            ))}
          </ol>
          {!anyChips && <p className="text-sm text-slate-600">The model made no picks for this conversation: it learned from it.</p>}
          <EndingPill outcome={detail.outcome} quality={detail.quality} />
        </section>
        <section aria-label="What the model would do" className="space-y-3 rounded-md border border-slate-200 p-4">
          <h3 className="text-sm font-semibold text-slate-900">What the model would do</h3>
          {detail.replay ? (
            <>
              <ol aria-label="Replayed steps" className="space-y-3">
                {detail.replay.steps.map((s) => (
                  <li key={s.index} data-step={s.index} className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                    <span className="font-medium text-slate-900">{s.index}. {s.action_name}</span>
                    <Reaction value={s.reaction} />
                  </li>
                ))}
              </ol>
              <EndingPill outcome={detail.replay.outcome} quality={detail.replay.quality} />
            </>
          ) : <p className="text-sm text-slate-600">No replay for this conversation.</p>}
        </section>
      </div>
    </div>
  );
}
