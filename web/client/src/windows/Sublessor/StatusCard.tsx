import { useQueryClient } from "@tanstack/react-query";
import { Building2, CalendarDays, FileText, RefreshCw } from "lucide-react";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult, type Listing } from "../../api/client";
import { Badge, StatusBadge, statusTone } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Chip } from "../../design/Chip";
import { PhotoGallery } from "../../design/PhotoGallery";
import { Refusal } from "../../design/Refusal";
import { TrustChain } from "../../design/TrustChain";
import { useToast } from "../../design/Toast";
import { formatDate, formatDateRange, formatMoney } from "../../format";

/** The status pill's words (root section 7's listing states). */
export const LISTING_STATUS: Record<string, string> = {
  draft: "Draft",
  pending_landlord: "Waiting for landlord",
  live: "Live",
  on_hold: "On hold",
  filled: "Filled",
  rejected: "Rejected",
  blocked: "Blocked",
  flagged: "Under review",
  removed: "Removed",
  landlord_no_response: "No response",
};

interface Props {
  listing: Listing;
  /** A live listing: a small photo beside the status, with dates, landlord and lease under
   * **Listing details**, so the audience spotlight and the deck stay in view (L8-L9 at 640 px). */
  compact?: boolean;
}

/**
 * The listing's status card (web/CLAUDE.md 6.3, root 14.2): its photos, facts and dates, the status
 * with the service's own headline and next step (R-UX-01): pending, live, blocked (with the reason),
 * rejected (with the reason), or no response with **Resend** (R-TRUST-03), plus the three-step chain
 * of trust for this listing (owner verified -> tenant confirmed -> student verified, web 3.2). It
 * follows the landlord's and staff's decisions in other windows through the live stream.
 */
export function StatusCard({ listing: l, compact = false }: Props) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const tone = statusTone(l.status);

  const resend = async () => {
    setBusy(true);
    setRefusal(null);
    try {
      const result = await api.resendListing(l.id, l.sublessor_id);
      if (result.ok) push({ title: result.message, body: result.next_step || undefined, tone: "sage", kind: "result" });
      else setRefusal(result);
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(false);
      void queryClient.invalidateQueries({ queryKey: keys.listingsOf(l.sublessor_id) });
    }
  };

  const lines = (
    <>
      <p className="status__line">
        <CalendarDays aria-hidden="true" />
        <span>
          {formatDateRange(l.start_date, l.end_date)}
          {l.dates_adjusted && <em className="room__adjusted"> (dates set for the demo)</em>}
        </span>
      </p>
      <p className="status__line">
        <Building2 aria-hidden="true" />
        <span>
          Landlord: {l.landlord_company ?? "none"}{" "}
          {l.landlord_company && (
            <Badge tone={l.landlord_verified ? "sage" : "brick"}>{l.landlord_verified ? "Verified" : "Not verified"}</Badge>
          )}
        </span>
      </p>
      <p className="status__line">
        <FileText aria-hidden="true" />
        <span>
          {l.lease_on_file ? "Lease on file" : "No lease on file"}
          {l.lease_end ? ` · ends ${formatDate(l.lease_end)}` : ""} (simulated)
        </span>
      </p>
    </>
  );

  return (
    <article className={compact ? "status status--compact" : "status"} aria-label={`Your listing in ${l.neighborhood}`}>
      <PhotoGallery photos={l.photos} neighborhood={l.neighborhood} />
      <div className="status__body">
        <div className="status__head">
          <div>
            <h2 className="status__place">{l.neighborhood}</h2>
            <p className="status__rent">
              {formatMoney(l.rent)}
              <span>/month</span>
            </p>
          </div>
          <StatusBadge status={l.status} label={LISTING_STATUS[l.status] ?? l.status.replace(/_/g, " ")} />
        </div>
        <p className={`status__headline status__headline--${tone}`} role="status">
          {l.headline}
          {l.next_step && <span className="status__next">Next: {l.next_step}</span>}
        </p>
        {l.can_resend && (
          <Button icon={<RefreshCw />} busy={busy} onClick={() => void resend()}>
            Resend
          </Button>
        )}
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
        <TrustChain chain={l.trust} />
        {!compact && lines}
        <div className="status__badges">
          <Badge tone="neutral">{l.badge}</Badge>
        </div>
        <details className="status__details">
          <summary>Listing details</summary>
          {compact && lines}
          {l.facts.length > 0 && (
            <ul className="person__chips" aria-label="Room facts">
              {l.facts.map((f) => (
                <li key={f}>
                  <Chip kind="fact">{f}</Chip>
                </li>
              ))}
            </ul>
          )}
          <p>
            Household: {Object.entries(l.household).map(([q, a]) => `${q}: ${a}`).join(" · ") || "not given"}
          </p>
          <p>Roommates staying: {l.roommates.join(", ") || "none"}</p>
          <p className="status__muted">{l.description}</p>
          {l.listing_text && <p className="status__muted">Your text: “{l.listing_text}”</p>}
          {l.price_text && <p className="status__muted">Price reference when you listed (advice only): {l.price_text}</p>}
        </details>
      </div>
    </article>
  );
}
