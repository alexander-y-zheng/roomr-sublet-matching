import { CircleCheck, FlaskConical, Globe, ShieldCheck, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import "./Badge.css";

/** Status colors are the same in every window (web/CLAUDE.md 5.1): sage = pass/verified, amber =
 * pending/warning, brick = fail/refused, sky = learning/info. */
export type Tone = "sage" | "amber" | "brick" | "sky" | "neutral";

interface Props {
  tone?: Tone;
  icon?: ReactNode;
  children: ReactNode;
  title?: string;
}

export function Badge({ tone = "neutral", icon, children, title }: Props) {
  return (
    <span className={`badge badge--${tone}`} title={title}>
      {icon && (
        <span className="badge__icon" aria-hidden="true">
          {icon}
        </span>
      )}
      {children}
    </span>
  );
}

/** R-DATA-02: every Roomr user and listing is synthetic; a listing built from a real scraped room
 * says "Synthetic · real room facts". */
export function SyntheticBadge({ source }: { source?: string | null }) {
  return <Badge tone="neutral">{source === "scraped" ? "Synthetic · real room facts" : "Synthetic"}</Badge>;
}

/** Every simulated check's result carries this badge (root section 10). */
export function SimulatedBadge() {
  return (
    <Badge tone="sky" icon={<FlaskConical />}>
      Simulated check
    </Badge>
  );
}

export function VerifiedBadge({ children = "Verified" }: { children?: ReactNode }) {
  return (
    <Badge tone="sage" icon={<ShieldCheck />}>
      {children}
    </Badge>
  );
}

/** Red: a check that failed for good (a locked account). An unverified student who can still try
 * is amber: `<StatusBadge status="unverified" label="Not verified" />`. */
export function NotVerifiedBadge({ children = "Locked" }: { children?: ReactNode }) {
  return (
    <Badge tone="brick" icon={<TriangleAlert />}>
      {children}
    </Badge>
  );
}

/** R-AGG-01: a room found elsewhere is never a Roomr listing. */
export function UnverifiedExternalBadge() {
  return (
    <Badge tone="amber" icon={<TriangleAlert />}>
      Unverified · not on Roomr
    </Badge>
  );
}

/** R-DATA-02: an Around Boston room is a real post shown as room facts, not synthetic. */
export function RealFactsBadge() {
  return <Badge tone="neutral">Real listing · room facts only</Badge>;
}

/** Where an Around Boston room was found ("Craigslist", a portal's host name). */
export function SourceBadge({ name }: { name: string }) {
  return (
    <Badge tone="neutral" icon={<Globe />}>
      {name}
    </Badge>
  );
}

// The same scheme as the Streamlit backup (demo/views/components.py LISTING_TONES, DEAL_TONES):
// a held room and a fresh match are going well (green); waiting on someone, including a landlord who
// didn't answer (the sublessor can resend), is amber; failed, refused or cancelled is red.
const SAGE = new Set([
  "live", "on_hold", "filled", "matched", "landlord_approved", "signed", "paid", "moved_in", "completed",
  "verified", "pass", "approved", "held", "released_to_sublessor", "returned_to_subletter", "cleared",
]);
const AMBER = new Set([
  "draft", "pending_landlord", "landlord_no_response", "proposed", "roommates_approved", "landlord_pending",
  "pending", "unverified", "open", "expired",
]);
const BRICK = new Set(["rejected", "blocked", "flagged", "removed", "cancelled", "fail", "failed", "locked", "fraud_confirmed"]);

/** The tone of any status the API reports (listing, match, approval, payment, check, staff item). */
export function statusTone(status: string): Tone {
  if (SAGE.has(status)) return "sage";
  if (AMBER.has(status)) return "amber";
  if (BRICK.has(status)) return "brick";
  return "neutral";
}

/** A status pill: `label` is the text to show ("Live", "Waiting for landlord"); the tone comes
 * from the raw status. */
export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const tone = statusTone(status);
  return (
    <Badge tone={tone} icon={tone === "sage" ? <CircleCheck /> : tone === "brick" ? <TriangleAlert /> : undefined}>
      {label ?? status.replace(/_/g, " ")}
    </Badge>
  );
}
