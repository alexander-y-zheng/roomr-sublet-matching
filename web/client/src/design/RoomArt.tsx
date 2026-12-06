import { DoorOpen, House } from "lucide-react";
import { pick, stableHash } from "./hash";
import "./RoomArt.css";

// Soft warm gradients (web/CLAUDE.md 5.2); the neighborhood name sits on them in ink.
export const ROOM_GRADIENTS = [
  ["#f9d9c9", "#f3b9a2"],
  ["#f7e4bf", "#efc98a"],
  ["#dcebdc", "#b9d6bf"],
  ["#dbe7f3", "#b5cde4"],
  ["#efdcec", "#dcbad6"],
  ["#f4e1d2", "#e2bfa3"],
] as const;

interface Props {
  neighborhood: string;
  /** Hidden from screen readers when it only sits under a photo. */
  decorative?: boolean;
}

/** The placeholder under every room photo, and the whole picture when a room has none or a photo
 * fails to load (web/CLAUDE.md 3.4 and 5.2): a gradient picked from the neighborhood name, a
 * line-art house or door, and the name in Fraunces. */
export function RoomArt({ neighborhood, decorative = false }: Props) {
  const [from, to] = pick(ROOM_GRADIENTS, neighborhood);
  const Icon = stableHash(`${neighborhood}|icon`) % 2 === 0 ? House : DoorOpen;
  return (
    <div
      className="room-art"
      style={{ background: `linear-gradient(135deg, ${from}, ${to})` }}
      role={decorative ? undefined : "img"}
      aria-label={decorative ? undefined : `No photo: a room in ${neighborhood}`}
      aria-hidden={decorative ? true : undefined}
    >
      <Icon className="room-art__icon" strokeWidth={1.25} aria-hidden="true" />
      <span className="room-art__name">{neighborhood}</span>
    </div>
  );
}
