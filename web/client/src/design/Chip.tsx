import { Check, Flag, Heart, Sparkles, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import "./Chip.css";

/** reason = sage, watch-out = amber, flag = brick, cf = sky (the "Because you liked ..." reason,
 * the learning color), fact = a neutral room fact. */
export type ChipKind = "reason" | "watchout" | "flag" | "cf" | "fact";

const ICONS: Record<ChipKind, ReactNode> = {
  reason: <Check />,
  watchout: <TriangleAlert />,
  flag: <Flag />,
  cf: <Sparkles />,
  fact: null,
};

interface Props {
  kind?: ChipKind;
  children: ReactNode;
  /** `lg`: card reasons and watch-outs, at least 18 px (web/CLAUDE.md 5.2). */
  size?: "md" | "lg";
  /** A likeable fact chip ("♥ this detail"): rendered as a toggle button. */
  onToggle?: () => void;
  pressed?: boolean;
}

export function Chip({ kind = "fact", children, size = "md", onToggle, pressed }: Props) {
  const className = `chip chip--${kind} chip--${size}${pressed ? " chip--pressed" : ""}`;
  const icon = onToggle ? <Heart fill={pressed ? "currentColor" : "none"} /> : ICONS[kind];
  const content = (
    <>
      {icon && (
        <span className="chip__icon" aria-hidden="true">
          {icon}
        </span>
      )}
      <span>{children}</span>
    </>
  );
  if (onToggle) {
    return (
      <button type="button" className={className} aria-pressed={pressed ?? false} onClick={onToggle}>
        {content}
      </button>
    );
  }
  return <span className={className}>{content}</span>;
}
