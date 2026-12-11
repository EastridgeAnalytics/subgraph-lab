// Subtle invitation ribbon inside graph exploration views to upgrade to Bridgr for full visual graph exploration.
import { cx } from "./ui";

const BRIDGR_URL = "https://www.bridgr-platform.com";

export function BridgrRibbon({ theme = "light" }: { theme?: "light" | "dark" }) {
  const dark = theme === "dark";
  return (
    <div
      className={cx(
        "flex flex-wrap items-center justify-between gap-2.5 border-t px-4 py-2.5 text-[13px]",
        dark
          ? "border-[#e8a317]/30 bg-[#e8a317]/12 text-slate-100"
          : "border-[#f0d49a] bg-[#fdf6e7] text-[#08223b]",
      )}
    >
      <span>
        Upgrade to{" "}
        <strong className={dark ? "text-[#ffd36a]" : "text-[#08223b]"}>Bridgr</strong> at{" "}
        <a
          href={BRIDGR_URL}
          target="_blank"
          rel="noopener noreferrer"
          className={cx(
            "font-bold underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2",
            dark
              ? "text-[#ffd36a] hover:text-white focus-visible:outline-[#ffd36a]"
              : "text-[#08223b] hover:text-[#12385c] focus-visible:outline-[#08223b]",
          )}
        >
          www.bridgr-platform.com
        </a>{" "}
        to get the full graph visual exploration suite.
      </span>
      <a
        href={BRIDGR_URL}
        target="_blank"
        rel="noopener noreferrer"
        className={cx(
          "inline-flex shrink-0 items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-bold whitespace-nowrap transition-[background-color,border-color] duration-150 focus-visible:outline-2 focus-visible:outline-offset-2",
          dark
            ? "border-[#e8a317] bg-[#e8a317] text-[#08223b] hover:bg-[#f2b42c] focus-visible:outline-[#ffd36a]"
            : "border-[#f0d49a] bg-white/85 text-[#08223b] hover:border-[#e8a317] hover:bg-white focus-visible:outline-[#08223b]",
        )}
      >
        Visit Bridgr <span aria-hidden="true">&rarr;</span>
      </a>
    </div>
  );
}
