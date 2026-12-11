// Eastridge Atlas UI kit: gallery white, subtle cool stone surfaces, deep Eastridge navy (#08223b), warm gold (#e8a317).
// Page, Card, Button, Field, Stat, Tabs, Notice, Table.
import {
  forwardRef, useId, useRef,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type KeyboardEvent, type ReactNode,
  type SelectHTMLAttributes, type TextareaHTMLAttributes,
} from "react";

/** Joins class names, dropping the falsy ones. */
export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#08223b]";

// ---- Page ---------------------------------------------------------------------------------------------------
/** A screen: its title, one line saying what it is for, and the screen itself. `actions` sits at the top right. */
export function Page({ title, purpose, actions, children }: {
  title: string; purpose: ReactNode; actions?: ReactNode; children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 id={id} className="font-display text-[28px] leading-tight font-extrabold tracking-[-0.03em] text-[#08223b]">
            {title}
          </h1>
          <p className="mt-1.5 max-w-[65ch] text-[14.5px] text-[#526277]">{purpose}</p>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
      </header>
      {children}
    </section>
  );
}

// ---- Card ---------------------------------------------------------------------------------------------------
/** A clean architectural panel. With a `title` it is a labelled region (screen readers and tests can find it by name). */
export function Card({ title, description, actions, tone = "white", children, className }: {
  title?: string; description?: ReactNode; actions?: ReactNode; tone?: "white" | "surface"; children: ReactNode; className?: string;
}) {
  const id = useId();
  return (
    <section aria-labelledby={title ? id : undefined}
      className={cx(
        "rounded-2xl border border-[#e2e8f0] p-5 sm:p-6",
        tone === "surface" ? "bg-[#f5f7fa]" : "bg-white",
        className,
      )}>
      {(title || description || actions) && (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 id={id} className="font-display text-[19px] font-bold tracking-[-0.02em] text-[#08223b]">{title}</h2>}
            {description && <p className="mt-1 max-w-[68ch] text-sm text-[#526277]">{description}</p>}
          </div>
          {actions}
        </div>
      )}
      <div className={cx(title || description || actions ? "mt-4" : undefined, "space-y-4")}>{children}</div>
    </section>
  );
}

// ---- Button -------------------------------------------------------------------------------------------------
function Spinner() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" className="h-4 w-4 animate-spin">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" className="opacity-25" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

/** A real `<button type="button">`. `busy` disables it and shows a spinner. Takes a ref. */
export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "gold"; size?: "md" | "sm"; busy?: boolean;
}>(function Button({ variant = "secondary", size = "md", busy = false, disabled, className, children, type = "button", ...rest }, ref) {
  return (
    <button {...rest} ref={ref} type={type} disabled={disabled || busy} aria-busy={busy || undefined}
      className={cx(
        "inline-flex items-center justify-center gap-2 font-semibold whitespace-nowrap transition-[background-color,border-color,transform] duration-150 ease-out active:enabled:scale-[0.985]",
        "disabled:cursor-not-allowed disabled:opacity-45",
        size === "sm" ? "min-h-8 rounded-lg px-3 text-[13px]" : "min-h-[38px] rounded-[9px] px-4 text-[13.5px]",
        FOCUS,
        variant === "primary"
          ? "border border-[#08223b] bg-[#08223b] text-white hover:border-[#12385c] hover:bg-[#12385c] disabled:hover:bg-[#08223b]"
          : variant === "gold"
            ? "border border-[#e8a317] bg-[#e8a317] font-bold text-[#08223b] hover:border-[#f2b42c] hover:bg-[#f2b42c] disabled:hover:bg-[#e8a317]"
            : "border border-[#cbd5e1] bg-white text-[#0b1826] hover:border-[#94a3b8] hover:bg-[#f5f7fa] disabled:hover:bg-white",
        className)}>
      {busy && <Spinner />}
      {children}
    </button>
  );
});

// ---- Field --------------------------------------------------------------------------------------------------
type FieldBase = { label: string; hint?: ReactNode; error?: string | null };
export type FieldProps =
  | (FieldBase & { as?: "input" } & InputHTMLAttributes<HTMLInputElement>)
  | (FieldBase & { as: "select" } & SelectHTMLAttributes<HTMLSelectElement>)
  | (FieldBase & { as: "textarea" } & TextareaHTMLAttributes<HTMLTextAreaElement>);

const CONTROL = "block w-full rounded-[9px] border bg-white px-3 py-2 text-sm text-[#0b1826] placeholder:text-slate-400 " +
  "transition-[border-color] duration-150 disabled:bg-[#f5f7fa] disabled:text-[#526277] focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-[#08223b]";

export function Field(props: FieldProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const { label, hint, error } = props;
  const shared = {
    id,
    "aria-describedby": [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(" ") || undefined,
    "aria-invalid": error ? true : undefined,
  } as const;
  const cls = (extra?: string) => cx(CONTROL, error ? "border-red-500" : "border-[#cbd5e1] focus:border-[#08223b]", extra);

  let control: ReactNode;
  if (props.as === "select") {
    const { label: _l, hint: _h, error: _e, as: _a, className, ...rest } = props;
    control = <select {...rest} {...shared} className={cls(className)} />;
  } else if (props.as === "textarea") {
    const { label: _l, hint: _h, error: _e, as: _a, className, ...rest } = props;
    control = <textarea {...rest} {...shared} className={cls(className)} />;
  } else {
    const { label: _l, hint: _h, error: _e, as: _a, className, ...rest } = props;
    control = <input {...rest} {...shared} className={cls(className)} />;
  }

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-[13px] font-semibold text-[#08223b]">{label}</label>
      {control}
      {hint && <p id={hintId} className="text-[13px] text-[#526277]">{hint}</p>}
      {error && <p id={errorId} className="text-[13px] font-medium text-red-700">{error}</p>}
    </div>
  );
}

// ---- Stat ---------------------------------------------------------------------------------------------------
/** One number or word with its label above it. Put several in a grid. */
export function Stat({ label, value, hint, accent, meter }: {
  label: string; value: ReactNode; hint?: ReactNode; accent?: "emerald" | "crimson" | "navy"; meter?: number;
}) {
  return (
    <dl className="rounded-xl border border-[#e2e8f0] bg-[#f5f7fa] px-4 py-3.5">
      <dt className="text-[13px] font-medium text-[#526277]">{label}</dt>
      <dd className={cx(
        "mt-1 font-display text-2xl font-extrabold tracking-[-0.03em] tabular-nums",
        accent === "emerald" ? "text-[#059669]" : accent === "crimson" ? "text-[#dc2626]" : "text-[#08223b]",
      )}>
        {value}
      </dd>
      {meter !== undefined && (
        <dd aria-hidden="true" className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[#e2e8f0]">
          <div className="h-full rounded-full bg-[#059669]" style={{ width: `${Math.min(100, Math.max(2, meter))}%` }} />
        </dd>
      )}
      {hint && <dd className="mt-1 text-xs text-[#526277]">{hint}</dd>}
    </dl>
  );
}

// ---- Tabs ---------------------------------------------------------------------------------------------------
export interface TabDef { id: string; label: string }

/** Controlled tabs. Arrow keys, Home and End move between tabs. */
export function Tabs({ tabs, value, onChange, label, variant = "underline", children }: {
  tabs: TabDef[]; value: string; onChange: (id: string) => void; label: string; variant?: "underline" | "pill"; children: ReactNode;
}) {
  const base = useId();
  const buttons = useRef<Record<string, HTMLButtonElement | null>>({});

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const at = Math.max(0, tabs.findIndex((t) => t.id === value));
    let to = at;
    if (e.key === "ArrowRight") to = (at + 1) % tabs.length;
    else if (e.key === "ArrowLeft") to = (at - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = tabs.length - 1;
    else return;
    e.preventDefault();
    onChange(tabs[to].id);
    buttons.current[tabs[to].id]?.focus();
  };

  return (
    <div>
      <div
        role="tablist"
        aria-label={label}
        onKeyDown={onKeyDown}
        className={variant === "pill"
          ? "inline-flex rounded-full border border-[#e2e8f0] bg-[#f5f7fa] p-0.5"
          : "flex gap-1 border-b border-[#e2e8f0]"}
      >
        {tabs.map((t) => {
          const active = t.id === value;
          return (
            <button key={t.id} type="button" role="tab" id={`${base}-tab-${t.id}`} aria-selected={active}
              aria-controls={`${base}-panel`} tabIndex={active ? 0 : -1}
              ref={(el) => { buttons.current[t.id] = el; }} onClick={() => onChange(t.id)}
              className={cx(
                "text-[13px] font-semibold transition-[background-color,color,border-color] duration-150",
                FOCUS,
                variant === "pill"
                  ? cx("rounded-full px-3.5 py-1.5", active ? "bg-[#08223b] text-white" : "text-[#526277] hover:text-[#0b1826]")
                  : cx("-mb-px border-b-[2.5px] px-4 py-2.5",
                    active ? "border-[#e8a317] text-[#08223b]" : "border-transparent text-[#526277] hover:text-[#0b1826]"),
              )}>
              {t.label}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-tab-${value}`} className="pt-4">{children}</div>
    </div>
  );
}

// ---- Notice -------------------------------------------------------------------------------------------------
const NOTICE: Record<"info" | "success" | "warning" | "error", string> = {
  info: "border-[#cbd5e1] bg-[#f5f7fa] text-[#08223b]",
  success: "border-[#a7f3d0] bg-[#ecfdf5] text-[#065f46]",
  warning: "border-[#f0d49a] bg-[#fdf6e7] text-[#8a5b08]",
  error: "border-[#fecaca] bg-[#fef2f2] text-[#991b1b]",
};

/** A message in a box. Errors and warnings are announced at once (role alert); info and success politely (role status). */
export function Notice({ kind = "info", title, children }: {
  kind?: "info" | "success" | "warning" | "error"; title?: string; children?: ReactNode;
}) {
  return (
    <div role={kind === "error" || kind === "warning" ? "alert" : "status"}
      className={cx("rounded-xl border px-4 py-3 text-sm", NOTICE[kind])}>
      {title && <p className="font-semibold">{title}</p>}
      {children && <div className={title ? "mt-1" : undefined}>{children}</div>}
    </div>
  );
}

// ---- Table --------------------------------------------------------------------------------------------------
export interface Column<Row> {
  key: string; header: string; render?: (row: Row) => ReactNode; align?: "left" | "right";
}

/** Columns and rows. A column with no `render` shows `row[key]`. No rows shows the `empty` text, never a bare header. */
export function Table<Row extends object>({ columns, rows, empty = "Nothing to show yet.", caption, rowKey }: {
  columns: Column<Row>[]; rows: Row[]; empty?: ReactNode; caption?: string; rowKey?: (row: Row, index: number) => string | number;
}) {
  const cell = (row: Row, c: Column<Row>): ReactNode =>
    c.render ? c.render(row) : String((row as Record<string, unknown>)[c.key] ?? "");
  const align = (c: Column<Row>) => (c.align === "right" ? "text-right tabular-nums" : "text-left");
  return (
    <div className="overflow-x-auto rounded-xl border border-[#e2e8f0]">
      <table className="min-w-full divide-y divide-[#e2e8f0] text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead className="bg-[#f5f7fa]">
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={cx("px-4 py-2.5 text-[13px] font-semibold text-[#526277]", align(c))}>{c.header}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-[#e2e8f0] bg-white">
          {rows.length === 0 ? (
            <tr><td colSpan={columns.length} className="px-4 py-6 text-center text-[#526277]">{empty}</td></tr>
          ) : rows.map((row, i) => (
            <tr key={rowKey ? rowKey(row, i) : i} className="transition-[background-color] duration-100 hover:bg-[#f5f7fa]/70">
              {columns.map((c) => <td key={c.key} className={cx("px-4 py-3 text-[#0b1826]", align(c))}>{cell(row, c)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
