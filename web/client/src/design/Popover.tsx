import { useEffect, useRef, type ReactNode, type RefObject } from "react";

/** Close an open popover on Escape or a press outside `ref` (shared by the trust chain and the
 * bell). Opening moves focus into the panel (its `[role=dialog]`); Escape closes it and returns
 * focus to the button inside `ref` that opened it. */
export function useDismiss(open: boolean, ref: RefObject<HTMLElement | null>, onClose: () => void): void {
  const latest = useRef(onClose);
  useEffect(() => {
    latest.current = onClose;
  });
  useEffect(() => {
    if (!open) return;
    ref.current?.querySelector<HTMLElement>("[role=dialog]")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      latest.current();
      ref.current?.querySelector<HTMLElement>("button[aria-expanded]")?.focus();
    };
    const onDown = (event: PointerEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) latest.current();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onDown);
    };
  }, [open, ref]);
}

export function PopoverPanel({ id, label, children, align = "start" }: { id: string; label: string; children: ReactNode; align?: "start" | "end" }) {
  return (
    <div id={id} className={`popover popover--${align}`} role="dialog" aria-label={label} tabIndex={-1}>
      {children}
    </div>
  );
}
