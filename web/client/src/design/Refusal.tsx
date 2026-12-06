import { CircleAlert, X } from "lucide-react";
import "./Refusal.css";

interface Props {
  message: string;
  /** What the user can do next (R-UX-01). */
  nextStep?: string | null;
  onDismiss?: () => void;
}

/** A failed check or refusal: what happened, and what to do next (R-UX-01). Red, announced to
 * screen readers. */
export function Refusal({ message, nextStep, onDismiss }: Props) {
  return (
    <div className="refusal" role="alert">
      <span className="refusal__icon" aria-hidden="true">
        <CircleAlert />
      </span>
      <div className="refusal__text">
        <p className="refusal__message">{message}</p>
        {nextStep ? <p className="refusal__next">{nextStep}</p> : null}
      </div>
      {onDismiss && (
        <button type="button" className="refusal__close" onClick={onDismiss} aria-label="Dismiss">
          <X aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
