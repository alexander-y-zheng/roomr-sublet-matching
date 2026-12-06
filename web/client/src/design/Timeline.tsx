import { Check, X } from "lucide-react";
import type { TimelineStep } from "../api/client";
import { formatDemoClock } from "../format";
import "./Timeline.css";

interface Props {
  steps: TimelineStep[];
  /** A cancelled deal: why, shown in red at the end ("A roommate said no."). */
  cancelText?: string | null;
}

/** The match status steps (web/CLAUDE.md 5.2): matched → proposed → roommates → landlord → signed
 * → paid → moved in → completed, from `MatchOut.steps`. Done steps are green with their time, the
 * current one amber, the rest grey; a cancelled deal ends in red with its reason. */
export function Timeline({ steps, cancelText }: Props) {
  return (
    <ol className="timeline" aria-label="Deal status">
      {steps.map((step) => (
        <li key={step.label} className={`timeline__step timeline__step--${step.state}`} aria-current={step.state === "current" ? "step" : undefined}>
          <span className="timeline__dot" aria-hidden="true">
            {step.state === "done" && <Check />}
          </span>
          <span className="timeline__label">{step.label}</span>
          {step.at && step.state === "done" && <span className="timeline__at">{formatDemoClock(step.at)}</span>}
          <span className="visually-hidden">{step.state === "done" ? " (done)" : step.state === "current" ? " (current step)" : " (to do)"}</span>
        </li>
      ))}
      {cancelText && (
        <li className="timeline__step timeline__step--cancelled">
          <span className="timeline__dot" aria-hidden="true">
            <X />
          </span>
          <span className="timeline__label">Cancelled: {cancelText}</span>
        </li>
      )}
    </ol>
  );
}
