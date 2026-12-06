import { motion } from "framer-motion";
import { Check, ChevronRight, Circle, X } from "lucide-react";
import { useId, useRef, useState } from "react";
import type { TrustChain as Chain, TrustStep } from "../api/client";
import { SimulatedBadge } from "./Badge";
import { PopoverPanel, useDismiss } from "./Popover";
import { useReduceMotion } from "./motion";
import "./TrustChain.css";
import "./Popover.css";

const STATUS_TEXT: Record<TrustStep["status"], string> = { pass: "passed", fail: "failed", pending: "not yet" };
// On the chain itself a step that hasn't passed says so, so a red or grey "Owner verified" never
// reads as a pass from the back row (S4 review round 1).
const INLINE_STATUS: Record<TrustStep["status"], string> = { pass: "", fail: "failed", pending: "not yet" };
const LIGHT_UP_S = 0.15; // steps light up left to right, about 150 ms apart (web/CLAUDE.md 5.3)

function StepIcon({ status }: { status: TrustStep["status"] }) {
  if (status === "pass") return <Check aria-hidden="true" />;
  if (status === "fail") return <X aria-hidden="true" />;
  return <Circle aria-hidden="true" />;
}

/**
 * The chain of trust (web/CLAUDE.md 3.2): owner verified → tenant confirmed by owner → student
 * verified, with only the steps the view passes in `chain.steps` (room cards: owner and tenant;
 * subletter cards: student; landlord queue items: all three). Passed steps are green, pending
 * grey and marked "not yet", failed red and marked "failed", with the reason under the chain. Clicking opens a popover explaining each step and the
 * "Simulated check" caption. On first view the steps light up left to right; a step that passes
 * while shown pulses once. Reduced motion shows them at once.
 */
export function TrustChain({
  chain,
  reasons = true,
}: {
  chain: Chain;
  /** Show a failed step's reason under the chain (off where the view already states it). */
  reasons?: boolean;
}) {
  const reduce = useReduceMotion();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const root = useRef<HTMLDivElement>(null);
  useDismiss(open, root, () => setOpen(false));

  const statuses = chain.steps.map((s) => `${s.key}:${s.status}`).join(",");
  const [seen, setSeen] = useState(statuses);
  const [pulsing, setPulsing] = useState<ReadonlySet<string>>(() => new Set());
  if (seen !== statuses) {
    const before = new Map(seen.split(",").map((pair) => pair.split(":") as [string, string]));
    setPulsing(new Set(chain.steps.filter((s) => s.status === "pass" && before.get(s.key) !== "pass").map((s) => s.key)));
    setSeen(statuses);
  }

  const summary = chain.steps.map((s) => `${s.label}: ${STATUS_TEXT[s.status]}`).join("; ");
  return (
    <div className="trust" ref={root}>
      <button
        type="button"
        className="trust__chain"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`Chain of trust. ${summary}. Show details`}
        onClick={() => setOpen((o) => !o)}
      >
        {chain.steps.map((step, i) => (
          <span key={step.key} className="trust__link">
            <motion.span
              className={`trust__step trust__step--${step.status}${pulsing.has(step.key) ? " trust__step--pulse" : ""}`}
              initial={reduce ? false : { opacity: 0.25, scale: 0.92 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: reduce ? 0 : i * LIGHT_UP_S, duration: 0.25 }}
            >
              <span
                className="trust__dot"
                onAnimationEnd={() => setPulsing((p) => (p.has(step.key) ? new Set([...p].filter((k) => k !== step.key)) : p))}
              >
                <StepIcon status={step.status} />
              </span>
              <span className="trust__label">
                {step.label}
                {INLINE_STATUS[step.status] && <span className="trust__state"> · {INLINE_STATUS[step.status]}</span>}
              </span>
            </motion.span>
            {i < chain.steps.length - 1 && <ChevronRight className="trust__arrow" aria-hidden="true" />}
          </span>
        ))}
      </button>
      {chain.steps
        .filter((s) => reasons && s.status === "fail" && s.detail)
        .map((s) => (
          <p key={s.key} className="trust__reason">
            {s.detail}
          </p>
        ))}
      {open && (
        <PopoverPanel id={panelId} label="Chain of trust">
          <div className="trust__head">
            <h3 className="trust__title">Chain of trust</h3>
            <button type="button" className="trust__close" aria-label="Close" onClick={() => setOpen(false)}>
              <X aria-hidden="true" />
            </button>
          </div>
          <ol className="trust__details">
            {chain.steps.map((step) => (
              <li key={step.key} className={`trust__detail trust__detail--${step.status}`}>
                <span className="trust__dot">
                  <StepIcon status={step.status} />
                </span>
                <div>
                  <p className="trust__detail-label">
                    {step.label} <span className="trust__detail-status">({STATUS_TEXT[step.status]})</span>
                  </p>
                  {step.detail && <p className="trust__detail-text">{step.detail}</p>}
                </div>
              </li>
            ))}
          </ol>
          <div className="trust__caption">
            <SimulatedBadge />
            <p>{chain.caption}</p>
          </div>
        </PopoverPanel>
      )}
    </div>
  );
}
