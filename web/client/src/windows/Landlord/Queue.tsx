import { useQueryClient } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { CalendarDays, Check, ClipboardCheck, Clock3, FileText, Quote, UserCheck, X } from "lucide-react";
import { useId, useState } from "react";
import { api, ApiError, keys, type ApiResult, type QueueItem as Item, type TrustChain as Chain } from "../../api/client";
import { Avatar } from "../../design/Avatar";
import { Badge, StatusBadge, SyntheticBadge, VerifiedBadge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Chip } from "../../design/Chip";
import { EmptyState } from "../../design/EmptyState";
import { PhotoGallery } from "../../design/PhotoGallery";
import { Refusal } from "../../design/Refusal";
import { TrustChain } from "../../design/TrustChain";
import { useToast } from "../../design/Toast";
import { formatDate, formatDateRange, formatDemoClock, formatMoney } from "../../format";
import { QUESTION_TITLES } from "../fields";

/** "Bedtime: 11 to 1" chips for the six answers (or a household's), in the questions' order. */
function AnswerChips({ answers, label }: { answers: Record<string, string>; label: string }) {
  const entries = Object.entries(answers);
  if (entries.length === 0) return <p className="landlord__muted">{label}: not given</p>;
  return (
    <ul className="queue__chips" aria-label={label}>
      {entries.map(([q, a]) => (
        <li key={q}>
          <Chip kind="fact">
            {QUESTION_TITLES[q] ?? q}: {a}
          </Chip>
        </li>
      ))}
    </ul>
  );
}

function StudentBadge({ verified }: { verified: boolean }) {
  return verified ? <VerifiedBadge>School email verified</VerifiedBadge> : <StatusBadge status="unverified" label="Not verified" />;
}

/** The chain a queue item shows: all three steps (web/CLAUDE.md 3.2). A listing item's student step
 * is the sublessor's; a subletter item's is the subletter being approved. */
export function queueChain(item: Item): Chain {
  const listing = item.listing.trust;
  if (item.kind !== "subletter" || !item.subletter_trust) return listing;
  const steps = [...listing.steps.filter((s) => s.key !== "student"), ...item.subletter_trust.steps];
  return { ...listing, steps, passed: steps.every((s) => s.status === "pass") };
}

/** "Requested Tue, Dec 8, 9:00 AM · reminder Thu, Dec 10, 9:00 AM (sent) · expires Fri, Dec 11,
 * 9:00 AM" (R-TRUST-03: 48 h reminder, 72 h expiry). */
export function dueText(item: Item): string {
  return (
    `Requested ${formatDemoClock(item.requested_at)} · reminder ${formatDemoClock(item.remind_at)}` +
    (item.reminded ? " (sent)" : "") +
    ` · expires ${formatDemoClock(item.expire_at)}`
  );
}

function ListingBody({ item }: { item: Item }) {
  const l = item.listing;
  return (
    <>
      <p className="queue__line">
        <CalendarDays aria-hidden="true" />
        <span>
          {formatDateRange(l.start_date, l.end_date)}
          {l.dates_adjusted && <em className="queue__adjusted"> (dates set for the demo)</em>}
        </span>
      </p>
      <div className="queue__badges">
        <Badge tone="neutral">{l.badge}</Badge>
      </div>
      {l.facts.length > 0 && (
        <ul className="queue__chips" aria-label="Room facts">
          {l.facts.map((f) => (
            <li key={f}>
              <Chip kind="fact">{f}</Chip>
            </li>
          ))}
        </ul>
      )}
      <div className="queue__person">
        <Avatar name={item.sublessor_name} size="sm" />
        <p>
          Sublessor: <strong>{item.sublessor_name}</strong>
          {item.sublessor_school ? `, ${item.sublessor_school}` : ""}
        </p>
        <SyntheticBadge />
        <StudentBadge verified={item.sublessor_verified} />
      </div>
      <p className="queue__line">
        <FileText aria-hidden="true" />
        <span>
          {l.lease_on_file ? "Lease on file" : "No lease on file"}
          {l.lease_end ? ` · lease ends ${formatDate(l.lease_end)}` : ""} (simulated)
        </span>
      </p>
      <AnswerChips answers={l.household} label="Household" />
      <p className="queue__muted">Roommates staying: {l.roommates.join(", ") || "none"}</p>
      {l.listing_text && (
        <p className="queue__note">
          <Quote aria-hidden="true" />
          <span>
            From the sublessor: “{l.listing_text}”
          </span>
        </p>
      )}
      <p className="queue__muted">{l.description}</p>
      {item.tenant_confirmation && (
        <p className="queue__tenant">
          <UserCheck aria-hidden="true" />
          <span>{item.tenant_confirmation}</span>
        </p>
      )}
    </>
  );
}

/** About the subletter: first name, school, badges, dates and coverage, the six answers, the match
 * date and the roommates who approved; no email, budget, work area, commute or note (R-PRIV-01). */
function SubletterBody({ item }: { item: Item }) {
  const name = item.subletter_name ?? "Subletter";
  const their = item.their_start && item.their_end ? formatDateRange(item.their_start, item.their_end) : "no active request";
  const sublet = item.sublet_start && item.sublet_end ? formatDateRange(item.sublet_start, item.sublet_end) : "—";
  return (
    <>
      <div className="queue__who">
        <Avatar name={name} size="lg" />
        <div>
          <p className="queue__name">{name}</p>
          <p className="queue__muted">{item.subletter_school ?? "School not given"}</p>
          <div className="queue__badges">
            <SyntheticBadge />
            <StudentBadge verified={item.subletter_verified} />
          </div>
        </div>
      </div>
      <p className="queue__line">
        <CalendarDays aria-hidden="true" />
        <span>
          Their dates: {their} · the sublet would run {sublet}
          {item.covered_pct !== null && item.covered_pct !== undefined ? ` (${item.covered_pct}% of their dates)` : ""}
        </span>
      </p>
      <AnswerChips answers={item.answers ?? {}} label="Their answers" />
      <p className="queue__line">
        <Check aria-hidden="true" />
        <span>
          Matched {item.matched_at ? formatDemoClock(item.matched_at) : "—"} · roommates who approved:{" "}
          {item.roommates_approved.length > 0 ? item.roommates_approved.join(", ") : "none"}
        </span>
      </p>
    </>
  );
}

/** What a queue item is, said once for its heading and its region label. */
export function itemTitle(item: Item): { kind: string; title: string } {
  const l = item.listing;
  return item.kind === "listing"
    ? { kind: "Listing", title: `${l.neighborhood} · ${formatMoney(l.rent)}/month` }
    : {
        kind: "Subletter for unit",
        title: `${item.subletter_name ?? "Subletter"} for ${item.sublessor_name}'s room in ${l.neighborhood} · ${formatMoney(l.rent)}/month`,
      };
}

interface ItemProps {
  item: Item;
  landlordUserId: number;
  reasons: string[];
}

/** One request: what it is, its chain of trust and due times, and **Approve**, or a reason and
 * **Reject** (both work whatever the landlord's demo response is, root section 10). A refusal (F8:
 * the subletter already has an active sublet) shows with its next step and changes nothing. */
function QueueCard({ item, landlordUserId, reasons }: ItemProps) {
  const queryClient = useQueryClient();
  const { push } = useToast();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  // Decided: the buttons stay off until the refetched queue drops the item (no double decision).
  const [decided, setDecided] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const selectId = useId();
  const { kind, title } = itemTitle(item);
  const l = item.listing;

  const decide = async (approve: boolean) => {
    setBusy(approve ? "approve" : "reject");
    setRefusal(null);
    try {
      const result = await api.landlordDecide(item.approval_id, item.kind === "listing" ? "listing" : "subletter", landlordUserId, approve, approve ? null : reason || null);
      if (result.ok) {
        setDecided(true);
        push({ title: result.message, body: result.next_step || undefined, tone: approve ? "sage" : "neutral", kind: "result" });
      } else setRefusal(result);
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(null);
      void queryClient.invalidateQueries({ queryKey: keys.landlordQueue(landlordUserId) });
      void queryClient.invalidateQueries({ queryKey: keys.landlordUnits(landlordUserId) });
    }
  };

  return (
    <article className={`queue__item queue__item--${item.kind}`} aria-label={`${kind}: ${title}`}>
      {item.kind === "listing" && <PhotoGallery photos={l.photos} neighborhood={l.neighborhood} />}
      <div className="queue__body">
        <div className="queue__head">
          <Badge tone="sky">{kind}</Badge>
          {item.reminded && <Badge tone="amber" icon={<Clock3 />}>Reminder sent</Badge>}
        </div>
        <h3 className="queue__title">{title}</h3>
        {item.kind === "listing" ? <ListingBody item={item} /> : <SubletterBody item={item} />}
        <TrustChain chain={queueChain(item)} />
        <p className="queue__due">
          <Clock3 aria-hidden="true" />
          <span>{dueText(item)}</span>
        </p>
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
        <div className="queue__actions" role="group" aria-label={`Decide: ${title}`}>
          <Button icon={<Check />} busy={busy === "approve"} disabled={busy !== null || decided} onClick={() => void decide(true)}>
            Approve
          </Button>
          <label className="queue__reason" htmlFor={selectId}>
            <span className="visually-hidden">Reason to reject</span>
            <select id={selectId} value={reason} onChange={(event) => setReason(event.target.value)}>
              <option value="">Pick a reason to reject</option>
              {reasons.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>
          <Button variant="danger" icon={<X />} busy={busy === "reject"} disabled={busy !== null || decided} onClick={() => void decide(false)}>
            Reject
          </Button>
        </div>
      </div>
    </article>
  );
}

interface Props {
  items: Item[];
  landlordUserId: number;
  reasons: string[];
  verified: boolean;
}

/**
 * The approval queue (web/CLAUDE.md 6.4, root 14.4): listings to approve (R-TRUST-01; approving
 * confirms the current tenant, R-TRUST-05) and subletters for a unit (R-TRUST-03), oldest first.
 * New items animate in when another window sends one (the live stream refetches the queue).
 */
export function Queue({ items, landlordUserId, reasons, verified }: Props) {
  return (
    <section className="queue" aria-labelledby="ll-queue">
      <h2 id="ll-queue" className="landlord__heading">
        Approval queue ({items.length})
      </h2>
      {items.length === 0 ? (
        <EmptyState title="No requests waiting" icon={<ClipboardCheck />}>
          {verified
            ? "You're all caught up. New listings and subletters to approve appear here within about 2 seconds."
            : "Listings under this account come here once ownership is verified."}
        </EmptyState>
      ) : (
        <ul className="queue__list">
          <AnimatePresence initial={false}>
            {items.map((item) => (
              <motion.li
                key={item.approval_id}
                layout
                initial={{ opacity: 0, y: 16 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, height: 0, marginBottom: 0 }}
                transition={{ duration: 0.25 }}
              >
                <QueueCard item={item} landlordUserId={landlordUserId} reasons={reasons} />
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      )}
    </section>
  );
}
