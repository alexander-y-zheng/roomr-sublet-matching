import { useEffect, useRef, type ReactNode, type RefObject } from "react";

/** Close an open popover on Escape or a click outside `ref` (shared by the trust chain and the bell). */
export function useDismiss(open: boolean, ref: RefObject<HTMLElement | null>, onClose: () => void): void {
  const latest = useRef(onClose);
  useEffect(() => {
    latest.current = onClose;
  });
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") latest.current();
    };
    const onDown = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node)) latest.current();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, [open, ref]);
}

export function PopoverPanel({ id, label, children, align = "start" }: { id: string; label: string; children: ReactNode; align?: "start" | "end" }) {
  return (
    <div id={id} className={`popover popover--${align}`} role="dialog" aria-label={label}>
      {children}
    </div>
  );
}
