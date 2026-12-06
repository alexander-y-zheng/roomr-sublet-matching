import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence } from "framer-motion";
import { Heart, ListPlus, Users } from "lucide-react";
import { useCallback, useState } from "react";
import { api, keys, type ApiResult, type Listing, type SubletterCard } from "../../api/client";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { Tabs } from "../../design/Tabs";
import { formatMoney } from "../../format";
import { MatchBanner, useMatchNews } from "../../features/deals/MatchBanner";
import { Matches, MATCH_PARAM } from "../../features/deals/Matches";
import { MatchOverlay } from "../../features/swipe/MatchOverlay";
import { useSession } from "../../session/SessionProvider";
import { setParams, useSearchParam } from "../../session/url";
import { PersonaCard } from "../PersonaCard";
import { VerifyPanel } from "../VerifyPanel";
import { ListingForm } from "./ListingForm";
import { LikesYou } from "./LikesYou";
import { ReviewPanel, type Reviewing } from "./Review";
import { SignUpForm } from "./SignUpForm";
import { Spotlight } from "./Spotlight";
import { LISTING_STATUS, StatusCard } from "./StatusCard";
import { SubletterDeck } from "./SubletterDeck";
import "../shared.css";
import "./Sublessor.css";

export const TABS = [
  { key: "swipe", label: "Swipe subletters" },
  { key: "likes", label: "Likes you" },
  { key: "matches", label: "Matches" },
] as const;

/** The open listing, kept in the URL so a reload keeps it (a sublessor with several rooms). */
export const LISTING_PARAM = "listing";

/** Which of this sublessor's rooms the window shows: the one picked (in the URL), else this
 * sublessor's room in the contrast pair (L8-L9: **View as strong match (A)** opens A's room), else a
 * room subletters can see or one in a deal, else the first. */
export function pickListing(listings: Listing[], picked: number | null, contrast: readonly number[]): Listing | null {
  return (
    listings.find((l) => l.id === picked) ??
    listings.find((l) => contrast.includes(l.id)) ??
    listings.find((l) => l.is_live || l.status === "on_hold") ??
    listings[0] ??
    null
  );
}

/** A verified sublessor: the listing form, or the status card, spotlight, review area and tabs. */
function Home({ userId, personaKey, name }: { userId: number; personaKey: string | null; name: string }) {
  const queryClient = useQueryClient();
  const listings = useQuery({ queryKey: keys.listingsOf(userId), queryFn: () => api.listingsOf(userId) });
  const matches = useQuery({ queryKey: keys.matches(userId), queryFn: () => api.matches(userId) });
  const contrast = useQuery({ queryKey: keys.contrastPeople, queryFn: api.contrastPeople });
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const picked = Number(useSearchParam(LISTING_PARAM)) || null;
  const [adding, setAdding] = useState(false);
  const [reviewing, setReviewing] = useState<(Reviewing & { listingId: number }) | null>(null);
  // A match made in the subletter's window (they liked back) gets a banner here; one made in this
  // window gets the overlay (root step 7 decision 4, web 5.3).
  // Matches are "already seen" as of the first read made since this window mounted, never a cached
  // list from before: a match made while the window showed someone else (A -> B -> A) is old news
  // then (it is in the bell and Matches), and no stale list can later turn one into a new banner.
  const { news, banner, onMatch, closeNews, closeBanner } = useMatchNews(matches.isFetchedAfterMount ? matches.data : undefined);
  const pair = contrast.data;
  const listing = listings.data ? pickListing(listings.data, picked, pair ? [pair.a_listing_id, pair.b_listing_id] : []) : null;
  const live = Boolean(listing?.is_live);
  const likes = useQuery({
    queryKey: keys.listingLikes(listing?.id ?? 0),
    queryFn: () => api.listingLikes(listing?.id ?? 0),
    enabled: live && listing !== null,
  });
  const review = useCallback(
    (from: Reviewing["from"]) => (card: SubletterCard) => {
      if (listing) setReviewing({ card, from, listingId: listing.id });
    },
    [listing],
  );
  const created = useCallback(
    (id: number) => {
      setAdding(false);
      setParams({ [LISTING_PARAM]: String(id) });
      void queryClient.invalidateQueries({ queryKey: keys.listingsOf(userId) });
    },
    [queryClient, userId],
  );

  if (listings.isError) return <Refusal message="Couldn't load your listings." nextStep="Reload the window." />;
  if (!listings.data) return <Card aria-busy="true">Loading…</Card>;
  if (!listing || adding) {
    return (
      <>
        {listing && <p className="sublessor__lead">Listing another room. Your other listings stay as they are.</p>}
        <ListingForm userId={userId} personaKey={personaKey} onCreated={created} onCancel={listing ? () => setAdding(false) : undefined} />
      </>
    );
  }

  const held = reviewing && reviewing.listingId === listing.id ? reviewing : null;
  const reasons = options.data?.pass_reasons ?? [];
  const panel = (r: Reviewing) => (
    <ReviewPanel
      key={`${listing.id}:${r.card.user_id}`}
      reviewing={r}
      listingId={listing.id}
      sublessorId={userId}
      place={listing.neighborhood}
      reasons={reasons}
      onDone={() => setReviewing(null)}
      onMatch={onMatch}
    />
  );
  const openMatches = (matches.data ?? []).filter((m) => m.open).length;
  const all = listings.data;
  return (
    <>
      {banner && (
        <MatchBanner
          text={`${banner.other} said yes to your room in ${banner.place} too.`}
          onOpenChat={() => {
            setParams({ tab: live ? "matches" : null, [MATCH_PARAM]: String(banner.matchId) });
            closeBanner();
          }}
          onClose={closeBanner}
        />
      )}
      <div className="sublessor__bar">
        {all.length > 1 && (
          <label className="sublessor__pick">
            <span>Your listing</span>
            <select value={listing.id} onChange={(event) => setParams({ [LISTING_PARAM]: event.target.value })}>
              {all.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.neighborhood} · {formatMoney(l.rent)} · {LISTING_STATUS[l.status] ?? l.status}
                </option>
              ))}
            </select>
          </label>
        )}
        <Button variant="ghost" size="sm" icon={<ListPlus />} onClick={() => setAdding(true)}>
          List another room
        </Button>
      </div>
      {/* Live: the audience spotlight comes first (L8-L9: in view without scrolling at 640 px), then
          a compact status card; otherwise the status card is the news. */}
      {live && (held?.from === "spotlight" ? panel(held) : <Spotlight listingId={listing.id} onReview={review("spotlight")} />)}
      <StatusCard key={listing.id} listing={listing} compact={live} />
      {live ? (
        <Tabs
          tabs={TABS.map((t) => ({ ...t, count: t.key === "likes" ? likes.data?.length : t.key === "matches" ? openMatches : undefined }))}
          label="Sublessor"
        >
          {(active) =>
            active === "likes" ? (
              held?.from === "likes" ? (
                panel(held)
              ) : (
                <LikesYou listingId={listing.id} onReview={review("likes")} />
              )
            ) : active === "matches" ? (
              <Matches userId={userId} personaKey={personaKey} />
            ) : held?.from === "spotlight" ? (
              // One set of ♥ Like / ✕ Pass on screen: the deck waits while a profile is held above.
              <p className="sublessor__paused" role="note">
                <Users aria-hidden="true" /> Reviewing {held.card.first_name} above. Your deck continues after that.
              </p>
            ) : (
              <SubletterDeck
                key={listing.id}
                listingId={listing.id}
                sublessorId={userId}
                place={listing.neighborhood}
                reasons={reasons}
                onMatch={onMatch}
                paused={news !== null}
              />
            )
          }
        </Tabs>
      ) : (
        <section className="sublessor__deals" aria-labelledby="sls-matches">
          <h2 id="sls-matches" className="sublessor__heading">
            Matches
          </h2>
          <p className="sublessor__lead">
            {listing.status === "on_hold" || listing.status === "filled" ? (
              <>
                <Heart aria-hidden="true" /> Your room is in a deal, so it&apos;s out of every deck. Follow it here.
              </>
            ) : listing.status === "pending_landlord" ? (
              <>
                <Users aria-hidden="true" /> Subletters can swipe on your room once it&apos;s live.
              </>
            ) : (
              <>
                <Users aria-hidden="true" /> Subletters can&apos;t see your room right now. The card above says what to do next.
              </>
            )}
          </p>
          <Matches userId={userId} personaKey={personaKey} />
        </section>
      )}
      <AnimatePresence>
        {news && (
          <MatchOverlay
            me={name}
            other={news.other}
            place={news.place}
            onOpenChat={() => {
              setParams({ tab: "matches", [MATCH_PARAM]: String(news.matchId) });
              closeNews();
            }}
            onKeepSwiping={closeNews}
          />
        )}
      </AnimatePresence>
    </>
  );
}

/**
 * The sublessor window (web/CLAUDE.md 6.3, root 14.2): a cast member's sign-up (MAIN), the
 * school-email retry, the listing form, then the listing's status card with its chain of trust, the
 * audience spotlight (L8-L9), and **Swipe subletters · Likes you · Matches** (L10-L11, F7-F9, M1).
 * Everything shown comes from `core/` through the API; nothing is decided here.
 */
export function SublessorWindow() {
  const session = useSession();
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  // The last school check per account, keyed by the reset generation too: a scenario load reuses ids.
  const [checks, setChecks] = useState<Record<string, ApiResult>>({});
  const queryClient = useQueryClient();
  const userId = session?.userId ?? null;
  const user = useQuery({ queryKey: keys.user(userId ?? 0), queryFn: () => api.user(userId ?? 0), enabled: userId !== null });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const generation = health.data?.top?.generation ?? "";

  const signedUp = useCallback(
    (id: number, check: ApiResult) => {
      setChecks((c) => ({ ...c, [`${generation}:${id}`]: check }));
      void queryClient.invalidateQueries({ queryKey: keys.user(id) });
      session?.setPersona(`user:${id}`);
    },
    [queryClient, session, generation],
  );

  if (!session) return null;
  const persona = session.persona;
  if (persona?.startsWith("signup:")) {
    const key = persona.slice("signup:".length);
    return <SignUpForm key={`${generation}:${key}`} personaKey={key} label={session.label} onSignedUp={signedUp} />;
  }
  const u = user.data;
  const ready = userId !== null && u && u.id === userId && u.role === "sublessor";
  let body = null;
  if (ready && !u.verified) {
    body = (
      <VerifyPanel
        key={`${generation}:${u.id}`}
        user={u}
        retryEmail={(u.persona_key ? demo.data?.retry_email[u.persona_key] : undefined) || u.email}
        last={checks[`${generation}:${u.id}`] ?? null}
        onChecked={(result) => setChecks((c) => ({ ...c, [`${generation}:${u.id}`]: result }))}
      />
    );
  } else if (ready) {
    body = <Home key={`${generation}:${u.id}`} userId={u.id} personaKey={u.persona_key} name={u.name} />;
  }
  return (
    <div className="sublessor">
      <PersonaCard compact={Boolean(ready && u.verified)} />
      {body ?? (userId !== null && !user.isError ? <Card aria-busy="true">Loading…</Card> : null)}
    </div>
  );
}
