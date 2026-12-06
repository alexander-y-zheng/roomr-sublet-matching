import { pick } from "./hash";
import "./Avatar.css";

// Warm fills with ink initials, each at least 4.5:1 (tests/tokens.test.ts).
export const AVATAR_FILLS = ["#f6c9b8", "#f3d9a4", "#cfe3d3", "#cddff0", "#e8d3ea", "#f1d6c4"] as const;

export function initialsOf(name: string): string {
  const words = name.trim().split(/[\s·]+/).filter(Boolean);
  const letters = words.length > 1 ? `${words[0]?.[0] ?? ""}${words[1]?.[0] ?? ""}` : (words[0] ?? "?").slice(0, 2);
  return letters.toUpperCase() || "?";
}

interface Props {
  name: string;
  size?: "sm" | "md" | "lg";
  /** Read the name to screen readers (off when the name is printed next to the avatar). */
  labelled?: boolean;
}

/** Initials art for a person (web/CLAUDE.md 3.4 and 5.2): people never get photos, because a stock
 * face on a synthetic person would present a real person as our user (root section 3). */
export function Avatar({ name, size = "md", labelled = false }: Props) {
  return (
    <span
      className={`avatar avatar--${size}`}
      style={{ background: pick(AVATAR_FILLS, name) }}
      role={labelled ? "img" : undefined}
      aria-label={labelled ? name : undefined}
      aria-hidden={labelled ? undefined : true}
    >
      {initialsOf(name)}
    </span>
  );
}
