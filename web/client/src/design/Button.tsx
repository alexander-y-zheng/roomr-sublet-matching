import { LoaderCircle } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import "./Button.css";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  /** `lg`: the swipe actions, at least 64 px tall (web/CLAUDE.md 5.2, readable from the back row). */
  size?: "sm" | "md" | "lg";
  icon?: ReactNode;
  /** Shows the button as busy and disables it while a request runs. */
  busy?: boolean;
}

/** Pill buttons (web/CLAUDE.md 5.2): primary (coral, Like and main actions), secondary, ghost and
 * danger (brick). Text colors pass WCAG AA on each fill (ink on coral, white on brick). */
export const Button = forwardRef<HTMLButtonElement, Props>(function Button(
  { variant = "primary", size = "md", icon, busy = false, className, children, disabled, type, ...rest },
  ref,
) {
  const classes = ["btn", `btn--${variant}`, `btn--${size}`, busy ? "btn--busy" : "", className ?? ""].filter(Boolean).join(" ");
  return (
    <button ref={ref} type={type ?? "button"} className={classes} disabled={disabled || busy} aria-busy={busy || undefined} {...rest}>
      {busy ? (
        <span className="btn__icon btn__spinner" aria-hidden="true">
          <LoaderCircle />
        </span>
      ) : (
        icon && (
          <span className="btn__icon" aria-hidden="true">
            {icon}
          </span>
        )
      )}
      {children}
    </button>
  );
});
