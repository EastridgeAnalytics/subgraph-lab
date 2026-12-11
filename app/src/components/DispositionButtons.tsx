// The reviewer's decision on one account or community: confirmed, false positive or needs more (page 04). Three buttons
// in a group; the one that is the current decision is pressed (and marked with a check, so it does not rely on colour).
// Under them, in words, what was decided, by whom when it is known, and that it is staged: it travels with the next push.
//
// The control does not call the lab. `onChoose` does, and the screen passes back `value`, `saving` and `error`.
import type { Disposition } from "../api/types";
import { cx } from "./ui";

export const DECISIONS: { id: Disposition; label: string }[] = [
  { id: "confirmed", label: "Confirmed" },
  { id: "false_positive", label: "False positive" },
  { id: "needs_more", label: "Needs more" },
];

export function decisionLabel(d: Disposition): string {
  return DECISIONS.find((x) => x.id === d)?.label ?? d;
}

export function DispositionButtons({ subject, value, by, staged = true, saving = false, error, disabledReason, onChoose }: {
  /** What is being decided, for screen readers: "A0011" or "community 3fa91c07". */
  subject: string;
  /** The decision on record, if any. */
  value?: Disposition | null;
  /** Who made it, when this screen knows. A decision loaded from the lab does not say. */
  by?: string | null;
  /** False when the lab took the decision but did not stage it for the next push. */
  staged?: boolean;
  saving?: boolean;
  /** Why the last attempt did not save. */
  error?: string | null;
  /** When set the buttons are off, and this says why. */
  disabledReason?: string | null;
  onChoose: (d: Disposition) => void;
}) {
  const off = saving || Boolean(disabledReason);
  const activeStyle: Record<Disposition, string> = {
    confirmed: "bg-[#dc2626] text-white",
    false_positive: "bg-[#059669] text-white",
    needs_more: "bg-[#e8a317] text-[#08223b]",
  };
  return (
    <div className="space-y-1.5">
      <div role="group" aria-label={`Decision for ${subject}`}
        className="inline-flex flex-nowrap items-center gap-0.5 rounded-[10px] border border-[#e2e8f0] bg-[#f5f7fa] p-0.5">
        {DECISIONS.map((d) => {
          const pressed = value === d.id;
          return (
            <button key={d.id} type="button" disabled={off} aria-pressed={pressed}
              aria-label={`Mark ${subject} as ${d.label.toLowerCase()}`} title={disabledReason ?? undefined}
              onClick={() => onChoose(d.id)}
              className={cx(
                "whitespace-nowrap rounded-[7px] px-2.5 py-1.5 text-xs font-semibold transition-[background-color,color] duration-150",
                "disabled:cursor-not-allowed disabled:opacity-45",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]",
                pressed
                  ? activeStyle[d.id]
                  : "bg-transparent text-[#526277] hover:bg-white/80 hover:text-[#0b1826] disabled:hover:bg-transparent")}>
              {pressed ? "✓ " : ""}{d.label}
            </button>
          );
        })}
      </div>
      {saving && <p role="status" className="text-xs text-[#526277]">Saving…</p>}
      {error && <p role="alert" className="text-xs font-semibold text-red-700">Not saved: {error}</p>}
      {!saving && value && (
        <p className="text-xs text-[#526277]">
          <span className="font-semibold text-[#08223b]">{decisionLabel(value)}{by ? ` by ${by}` : ""}.</span>{" "}
          {staged ? "Staged: it will travel with the next push." : "Recorded, but not staged: it will not travel with the next push."}
        </p>
      )}
    </div>
  );
}
