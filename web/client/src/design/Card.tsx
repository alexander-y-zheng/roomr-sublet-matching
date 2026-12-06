import type { HTMLAttributes, ReactNode } from "react";
import "./Card.css";

interface Props extends HTMLAttributes<HTMLElement> {
  as?: "section" | "article" | "div" | "aside";
  /** `flush`: no padding (a card whose top is a photo). */
  flush?: boolean;
  /** `highlight`: a coral ring (today's top pick, the audience spotlight). */
  highlight?: boolean;
  children: ReactNode;
}

export function Card({ as: Tag = "section", flush = false, highlight = false, className, children, ...rest }: Props) {
  const classes = ["card", flush ? "card--flush" : "", highlight ? "card--highlight" : "", className ?? ""]
    .filter(Boolean)
    .join(" ");
  return (
    <Tag className={classes} {...rest}>
      {children}
    </Tag>
  );
}
