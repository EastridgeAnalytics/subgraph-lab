// One conversation, two vertical timeline tracks side by side: what the agent did (each logged turn with top-3 picks)
// and what the model would do (replayed steps), highlighting the first turn where the model diverges.
import type { NaConversationDetail, NaLoggedTurn } from "../api/types";
import { outcomeText } from "./NaMap";
import { formatScore } from "./score";
import { cx } from "./ui";

const REACTION: Record<string, { text: string; tone: string }> = {
  helped: { text: "Helped", tone: "text-[#059669]" },
  neutral: { text: "Neutral", tone: "text-[#526277]" },
  unhelpful: { text: "Unhelpful", tone: "text-[#dc2626]" },
};

function Reaction({ value }: { value: string }) {
  const r = REACTION[value] ?? { text: value, tone: "text-[#526277]" };
  return <span className={cx("text-[13px] font-semibold", r.tone)}>{r.text}</span>;
}

const PILL: Record<string, string> = {
  resolved: "bg-[#ecfdf5] text-[#059669]",
  handed_off: "bg-[#fdf6e7] text-[#8a5b08]",
  asked_for_person: "bg-[#fef2f2] text-[#dc2626]",
  abandoned: "bg-[#f5f7fa] text-[#526277]",
};

export function EndingPill({ outcome, quality }: { outcome: string; quality: number }) {
  return (
    <p className="mt-auto flex flex-wrap items-center justify-between gap-3 border-t border-[#e2e8f0] pt-3.5 text-sm text-[#526277]">
      <span className="inline-flex items-center gap-2">
        <span>Ended:</span>
        <span data-outcome={outcome} className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", PILL[outcome] ?? PILL.abandoned)}>
          {outcomeText(outcome)}
        </span>
      </span>
      <span className="tabular-nums">Quality <strong className="text-[#08223b]">{Math.round(quality)}</strong></span>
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
          className={cx(
            "inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs",
            r === top ? "bg-[#e6eef8] font-semibold text-[#08223b]" : "bg-[#f5f7fa] text-[#526277]",
          )}>
          <span className="tabular-nums">{r.rank}.</span> {r.name}
          {r === top && <span className="ml-0.5 text-[11px] font-bold text-[#08223b]">(Top pick)</span>}
        </li>
      ))}
    </ol>
  );
}

export function NaConversationView({ detail }: { detail: NaConversationDetail }) {
  const anyChips = detail.logged.some((t) => t.recommendations.length > 0);
  const d = detail.device;
  // Find the first step index where the model replay diverged from the logged agent action
  const divergeStep = detail.replay
    ? detail.replay.steps.find((s, i) => detail.logged[i]?.action_id !== s.action_id)?.index ?? null
    : null;

  return (
    <div className="space-y-4">
      <p className="text-sm text-[#526277]">
        <strong className="font-mono text-[#08223b]">{detail.conversation_id}</strong>{" · "}
        Customer said: <span className="text-[#0b1826]">{detail.issue_reported}</span>
        {detail.issue_detected && detail.issue_detected !== detail.issue_reported && <> (read as: {detail.issue_detected})</>}
        {" · "}{d ? `${d.product}, ${d.family}, firmware ${d.firmware}` : "No device on record"}
      </p>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
        <section aria-label="What the agent did" className="flex flex-col rounded-2xl border border-[#e2e8f0] bg-white p-5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-display text-lg font-bold text-[#08223b]">What the agent did</h3>
            <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", PILL[detail.outcome] ?? PILL.abandoned)}>
              {outcomeText(detail.outcome)}
            </span>
          </div>

          <ol aria-label="Logged turns" className="relative my-5 space-y-5 pl-7 before:absolute before:bottom-2.5 before:left-[9px] before:top-2.5 before:w-0.5 before:bg-[#e2e8f0]">
            {detail.logged.map((t) => (
              <li key={t.turn_id} data-turn={t.index} className="relative text-sm">
                <span aria-hidden="true" className={cx(
                  "absolute -left-7 top-0.5 grid h-5 w-5 place-items-center rounded-full border-2 text-[11px] font-bold tabular-nums",
                  t.reaction === "unhelpful"
                    ? "border-[#dc2626] bg-[#fef2f2] text-[#dc2626]"
                    : t.reaction === "helped"
                      ? "border-[#059669] bg-[#ecfdf5] text-[#059669]"
                      : "border-[#cbd5e1] bg-white text-[#08223b]",
                )}>{t.index}</span>
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="font-semibold text-[#08223b]">{t.index}. {t.action_name}</span>
                  <Reaction value={t.reaction} />
                </div>
                <Chips turn={t} />
              </li>
            ))}
          </ol>

          {!anyChips && <p className="mb-3 text-sm text-[#526277]">The model made no picks for this conversation: it learned from it.</p>}
          <EndingPill outcome={detail.outcome} quality={detail.quality} />
        </section>

        <section aria-label="What the model would do" className="flex flex-col rounded-2xl border border-[#b7e6d4] bg-[#fbfefd] p-5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="font-display text-lg font-bold text-[#08223b]">What the model would do</h3>
            {detail.replay && (
              <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", PILL[detail.replay.outcome] ?? PILL.abandoned)}>
                {outcomeText(detail.replay.outcome)}
              </span>
            )}
          </div>

          {detail.replay ? (
            <>
              <ol aria-label="Replayed steps" className="relative my-5 space-y-5 pl-7 before:absolute before:bottom-2.5 before:left-[9px] before:top-2.5 before:w-0.5 before:bg-[#d1efe4]">
                {detail.replay.steps.map((s) => {
                  const isDiv = s.index === divergeStep;
                  return (
                    <li key={s.index} data-step={s.index} className="relative text-sm">
                      <span aria-hidden="true" className={cx(
                        "absolute -left-7 top-0.5 grid h-5 w-5 place-items-center rounded-full border-2 text-[11px] font-bold tabular-nums",
                        isDiv
                          ? "border-[#e8a317] bg-[#fdf6e7] text-[#8a5b08]"
                          : s.reaction === "helped"
                            ? "border-[#059669] bg-[#ecfdf5] text-[#059669]"
                            : "border-[#cbd5e1] bg-white text-[#08223b]",
                      )}>{s.index}</span>
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                        <span className="font-semibold text-[#08223b]">{s.index}. {s.action_name}</span>
                        <Reaction value={s.reaction} />
                      </div>
                      {isDiv && (
                        <p className="mt-1.5 rounded-lg border border-[#f0d49a] bg-[#fdf6e7] px-2.5 py-1.5 text-xs font-semibold text-[#8a5b08]">
                          First divergence from the agent's path
                        </p>
                      )}
                    </li>
                  );
                })}
              </ol>
              <EndingPill outcome={detail.replay.outcome} quality={detail.replay.quality} />
            </>
          ) : <p className="mt-4 text-sm text-[#526277]">No replay for this conversation.</p>}
        </section>
      </div>
    </div>
  );
}
