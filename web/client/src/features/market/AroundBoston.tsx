import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, MapPin, Send, TrainFront } from "lucide-react";
import { useState } from "react";
import { api, ApiError, keys, type ApiResult, type ExternalMatch } from "../../api/client";
import { Badge, RealFactsBadge, SourceBadge, UnverifiedExternalBadge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Chip } from "../../design/Chip";
import { EmptyState } from "../../design/EmptyState";
import { PhotoGallery } from "../../design/PhotoGallery";
import { Refusal } from "../../design/Refusal";
import { formatMoney } from "../../format";
import { ROOM_TYPES } from "../swipe/RoomCard";
import "./AroundBoston.css";

export const INVITE_SENT = "Invite sent: we'll let you know if they join";

/** One room found elsewhere (R-AGG-01): room facts only, its sources, the amber "Unverified · not
 * on Roomr" badge, the fit on dates, price and commute only (never a "match %"), the price check,
 * when it was seen, and **Ask them to join Roomr**. No link, title, original text or address. */
function ExternalCard({ entry, userId }: { entry: ExternalMatch; userId: number }) {
  const queryClient = useQueryClient();
  const card = entry.card;
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<ApiResult | null>(null);
  const invite = async () => {
    setBusy(true);
    setRefusal(null);
    try {
      const result = await api.invite(userId, card.key);
      if (!result.ok) setRefusal(result);
      await queryClient.invalidateQueries({ queryKey: keys.aroundBoston(userId) });
    } catch (error) {
      setRefusal({
        ok: false,
        message: error instanceof ApiError ? error.message : "Something went wrong on our side.",
        next_step: error instanceof ApiError && error.nextStep ? error.nextStep : "Try again, or reload the window.",
      });
    } finally {
      setBusy(false);
    }
  };
  const flagged = card.price_check === "fail";
  return (
    <article className={flagged ? "ext ext--flagged" : "ext"} aria-label={`Room elsewhere in ${card.neighborhood}`}>
      <PhotoGallery photos={card.photos} neighborhood={card.neighborhood} />
      <div className="ext__body">
        <div className="ext__badges">
          <UnverifiedExternalBadge />
          <RealFactsBadge />
          {card.sources.map((s) => (
            <SourceBadge key={s} name={s} />
          ))}
        </div>
        <div className="ext__head">
          <div className="ext__title">
            <h3 className="ext__place">{card.neighborhood}</h3>
            <p className="ext__rent">
              {formatMoney(card.rent)}
              <span>/month</span>
            </p>
          </div>
          <p className="ext__fit" aria-label={`${entry.fit_pct}% fit. ${entry.fit_label}`}>
            <span className="ext__fit-num">{entry.fit_pct}%</span>
            <span className="ext__fit-word">fit</span>
          </p>
        </div>
        <p className="ext__fit-label">{entry.fit_label}</p>
        <p className="ext__line">
          <CalendarDays aria-hidden="true" />
          <span>
            {card.dates_text} · {ROOM_TYPES[card.room_type] ?? card.room_type}
          </span>
        </p>
        <p className="ext__line">
          <TrainFront aria-hidden="true" />
          <span>
            {entry.commute_label}
            {card.transit_text ? ` · ${card.transit_text}` : ""}
          </span>
        </p>
        {entry.warning && (
          <p className="ext__warning" role="note">
            {entry.warning}
          </p>
        )}
        <div className="ext__check">
          {flagged ? (
            <Chip kind="flag" size="lg">
              {card.price_flag ?? "Price far below area median: possible scam"}
            </Chip>
          ) : card.price_check === "pass" ? (
            <Badge tone="sage">Price check passed</Badge>
          ) : (
            <Badge tone="neutral">Price check: not enough similar rooms</Badge>
          )}
          {flagged && card.price_flag_detail && <p className="ext__detail">{card.price_flag_detail}</p>}
          {card.price_reference_text && <p className="ext__detail">{card.price_reference_text}</p>}
        </div>
        {card.facts.length > 0 && (
          <ul className="ext__facts" aria-label="Room facts">
            {card.facts.map((f) => (
              <li key={f}>
                <Chip kind="fact">{f}</Chip>
              </li>
            ))}
          </ul>
        )}
        <p className="ext__description">{card.generated_description}</p>
        <p className="ext__meta">
          {card.seen_text} · {card.original_post_note}
        </p>
        {entry.invited ? (
          <p className="ext__invited" role="status">
            <Send aria-hidden="true" /> {INVITE_SENT}
          </p>
        ) : (
          <Button variant="secondary" icon={<Send />} busy={busy} onClick={() => void invite()}>
            Ask them to join Roomr
          </Button>
        )}
        {refusal && !refusal.ok && <Refusal message={refusal.message} nextStep={refusal.next_step} onDismiss={() => setRefusal(null)} />}
      </div>
    </article>
  );
}

/**
 * The Around Boston tab (web/CLAUDE.md 3.3, R-AGG-01, L5b): rooms the team's scrapers found on
 * Craigslist and six university portals that fit this subletter's dates and budget, cross-posts
 * merged, price-flagged ones last. Cards, never a swipe deck: they never match and have no chat.
 */
export function AroundBoston({ userId }: { userId: number }) {
  const found = useQuery({ queryKey: keys.aroundBoston(userId), queryFn: () => api.aroundBoston(userId) });
  if (found.isError) {
    const error = found.error;
    return (
      <Refusal
        message={error instanceof ApiError ? error.message : "Couldn't load the rooms found elsewhere."}
        nextStep={error instanceof ApiError && error.nextStep ? error.nextStep : "Reload the window."}
      />
    );
  }
  const data = found.data;
  if (!data) return <p aria-busy="true">Loading rooms found elsewhere…</p>;
  return (
    <section className="around" aria-labelledby="around-title">
      <h2 id="around-title" className="around__title">
        Around Boston
      </h2>
      <p className="around__headline">{data.headline}</p>
      <p className="around__why">
        Sublets are scattered over Craigslist, university portals and social media. Roomr pulls them into one place, merges
        duplicates and runs the same scam check. They aren&apos;t verified, so you can&apos;t match with them: ask the poster to
        join.
      </p>
      {data.entries.length === 0 ? (
        <EmptyState title="Nothing elsewhere fits yet" icon={<MapPin />}>
          {data.has_request
            ? "No room found elsewhere fits your dates and budget right now. A wider budget finds more."
            : "Tell us your dates and budget first, and we'll look around Boston for you."}
        </EmptyState>
      ) : (
        <div className="around__list">
          {data.entries.map((entry) => (
            <ExternalCard key={entry.card.key} entry={entry} userId={userId} />
          ))}
        </div>
      )}
    </section>
  );
}
