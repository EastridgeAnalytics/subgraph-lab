// A confirmation the reader has to answer: a modal alert dialog with a Cancel and a Confirm. Focus starts on Cancel,
// so Enter on a stray key never confirms; Escape, the backdrop and Cancel all say no. Tab stays inside, and focus goes
// back to where it was when the dialog closes. It renders nothing while `open` is false.
import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Button } from "./ui";

const FOCUSABLE = 'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])';

export function ConfirmDialog({ open, title, children, confirmLabel, cancelLabel = "Cancel", onConfirm, onCancel }: {
  open: boolean; title: string; children: ReactNode; confirmLabel: string; cancelLabel?: string;
  onConfirm: () => void; onCancel: () => void;
}) {
  const titleId = useId();
  const bodyId = useId();
  const panelRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const cancel = useRef(onCancel);
  cancel.current = onCancel; // the latest callback, without re-running the focus effect on every render

  useEffect(() => {
    if (!open) return;
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); cancel.current(); return; }
      if (e.key !== "Tab" || !panelRef.current) return;
      const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => !el.hasAttribute("disabled"));
      if (items.length === 0) return;
      const first = items[0], last = items[items.length - 1];
      const inside = panelRef.current.contains(document.activeElement);
      if (!inside || (e.shiftKey && document.activeElement === first)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); before?.focus(); };
  }, [open]);

  if (!open) return null;
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center p-5">
      <div className="absolute inset-0 bg-[#08182a]/55 backdrop-blur-[3px]" aria-hidden="true" onClick={() => cancel.current()} />
      <div ref={panelRef} role="alertdialog" aria-modal="true" aria-labelledby={titleId} aria-describedby={bodyId}
        className="relative max-h-full w-full max-w-lg overflow-y-auto rounded-2xl border border-[#e2e8f0] bg-white shadow-2xl">
        <div className="space-y-3 p-6">
          <h2 id={titleId} className="font-display text-xl font-bold tracking-[-0.02em] text-[#08223b]">{title}</h2>
          <div id={bodyId} className="space-y-3 text-sm text-[#0b1826]">{children}</div>
        </div>
        <div className="flex justify-end gap-2.5 border-t border-[#e2e8f0] bg-[#f5f7fa] px-6 py-4">
          <Button ref={cancelRef} onClick={onCancel}>{cancelLabel}</Button>
          <Button variant="primary" onClick={onConfirm}>{confirmLabel}</Button>
        </div>
      </div>
    </div>,
    document.body);
}
