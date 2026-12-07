import { AnimatePresence, motion } from "framer-motion";
import { Bell, CircleAlert, CircleCheck, Info, TriangleAlert, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLiveChange } from "../api/LiveProvider";
import type { Tone } from "./Badge";
import { useReduceMotion } from "./motion";
import "./Toast.css";

export const TOAST_MS = 5000; // auto-dismiss (web/CLAUDE.md 5.2)
const MAX_TOASTS = 4;

export interface ToastInput {
  title: string;
  body?: string;
  tone?: Tone;
  /** `notification`: a bell icon (something addressed to this persona happened elsewhere). */
  kind?: "notification" | "result";
  /** A new toast replaces any older one of the same group (Demo Control's "Loaded ..."). */
  group?: string;
  /** Kept when a scenario load clears the stack: the load's own result in Demo Control (S10). */
  keepOnLoad?: boolean;
}

interface ToastItem extends ToastInput {
  id: number;
}

interface ToastApi {
  push: (toast: ToastInput) => void;
  /** Dismiss every toast, or only those of one kind (notifications are cleared when the persona
   * changes or a scenario loads; the bell clears all when it opens, so none covers its list). */
  clear: (kind?: ToastInput["kind"]) => void;
}

const ToastContext = createContext<ToastApi>({ push: () => undefined, clear: () => undefined });

/** Toasts for this window: `useToast().push({...})`. */
export function useToast(): ToastApi {
  return useContext(ToastContext);
}

let nextId = 1;

/** The toast stack (web/CLAUDE.md 5.2 and 5.3): top-right, newest on top, each dismissed after
 * 5 s or by its close button, announced politely to screen readers. Toasts slide in, or fade in
 * under reduced motion. A scenario load clears the stack (S10): the previous preset's results and
 * notices ("Thanks for telling us.", "Priya declined.") don't belong to the new story; only a toast
 * marked `keepOnLoad` (the load's own "Loaded ...") stays. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const dismiss = useCallback((id: number) => setToasts((list) => list.filter((t) => t.id !== id)), []);
  const push = useCallback((toast: ToastInput) => {
    const item = { ...toast, id: nextId++ };
    setToasts((list) => [item, ...list.filter((t) => !toast.group || t.group !== toast.group)].slice(0, MAX_TOASTS));
  }, []);
  const generation = useRef<string | null | undefined>(undefined); // undefined until the first change
  useLiveChange((change) => {
    const load = change.reset || (generation.current !== undefined && change.generation !== generation.current);
    generation.current = change.generation;
    if (load) setToasts((list) => list.filter((t) => t.keepOnLoad));
  });
  const clear = useCallback(
    (kind?: ToastInput["kind"]) => setToasts((list) => (kind ? list.filter((t) => t.kind !== kind) : [])),
    [],
  );
  const api = useMemo(() => ({ push, clear }), [push, clear]);
  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className="toasts" role="status" aria-live="polite" aria-label="Notifications">
        <AnimatePresence initial={false}>
          {toasts.map((toast) => (
            <ToastView key={toast.id} toast={toast} onDismiss={dismiss} />
          ))}
        </AnimatePresence>
      </div>
    </ToastContext.Provider>
  );
}

const ICONS: Record<Tone, ReactNode> = {
  sage: <CircleCheck />,
  amber: <TriangleAlert />,
  brick: <CircleAlert />,
  sky: <Info />,
  neutral: <Info />,
};

function ToastView({ toast, onDismiss }: { toast: ToastItem; onDismiss: (id: number) => void }) {
  const reduce = useReduceMotion();
  useEffect(() => {
    const timer = window.setTimeout(() => onDismiss(toast.id), TOAST_MS);
    return () => window.clearTimeout(timer);
  }, [toast.id, onDismiss]);
  const tone = toast.tone ?? "sky";
  return (
    <motion.div
      layout={!reduce}
      className={`toast toast--${tone}`}
      initial={reduce ? { opacity: 0 } : { opacity: 0, x: 40 }}
      animate={{ opacity: 1, x: 0 }}
      exit={reduce ? { opacity: 0 } : { opacity: 0, x: 40 }}
      transition={{ duration: reduce ? 0.15 : 0.25 }}
    >
      <span className="toast__icon" aria-hidden="true">
        {toast.kind === "notification" ? <Bell /> : ICONS[tone]}
      </span>
      <div className="toast__text">
        <p className="toast__title">{toast.title}</p>
        {toast.body && <p className="toast__body">{toast.body}</p>}
      </div>
      <button type="button" className="toast__close" aria-label="Dismiss notification" onClick={() => onDismiss(toast.id)}>
        <X aria-hidden="true" />
      </button>
    </motion.div>
  );
}
