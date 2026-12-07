import { useState } from "react";
import { Button } from "../../design/Button";
import "./SwipeButtons.css";

export interface PassReason {
  value: string;
  label: string;
}

interface Props {
  /** ✕ Pass, with the reason picked in the tray (or none: the tray can be skipped). */
  onPass: (reason: string | null) => void;
  onLike: () => void;
  reasons: PassReason[];
  busy?: boolean;
  disabled?: boolean;
  /** Under the buttons: "← / → keys swipe too" on the deck. */
  hint?: string;
}

/**
 * ✕ Pass / ♥ Like, at least 64 px tall (web/CLAUDE.md 5.2). **✕ Pass** first opens the optional
 * reason chips (too far / too expensive / wrong dates / roommates / other, root 11.4): a chip passes
 * with that reason, and pressing **✕ Pass** again passes without one.
 */
export function SwipeButtons({ onPass, onLike, reasons, busy = false, disabled = false, hint }: Props) {
  const [open, setOpen] = useState(false);
  const pass = (reason: string | null) => {
    setOpen(false);
    onPass(reason);
  };
  return (
    <div className="swipebtns">
      <div className="swipebtns__row">
        <Button
          variant="secondary"
          size="lg"
          busy={busy}
          disabled={disabled}
          aria-expanded={open}
          onClick={() => (open ? pass(null) : setOpen(true))}
        >
          ✕ Pass
        </Button>
        <Button size="lg" busy={busy} disabled={disabled} onClick={onLike} data-swipe-like="">
          ♥ Like
        </Button>
      </div>
      {open && (
        <div className="swipebtns__tray" role="group" aria-label="Why pass? (optional)">
          <p className="swipebtns__ask">Why pass? Optional: pick a reason, or press ✕ Pass again.</p>
          <div className="swipebtns__reasons">
            {reasons.map((r) => (
              <button key={r.value} type="button" className="swipebtns__reason" disabled={busy} onClick={() => pass(r.value)}>
                {r.label}
              </button>
            ))}
            <button type="button" className="swipebtns__reason swipebtns__reason--ghost" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {hint && <p className="swipebtns__hint">{hint}</p>}
    </div>
  );
}
