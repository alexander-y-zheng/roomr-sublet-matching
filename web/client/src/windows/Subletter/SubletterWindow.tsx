import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AnimatePresence } from "framer-motion";
import { useCallback, useState } from "react";
import { MatchBanner, useMatchNews } from "../../features/deals/MatchBanner";
import { api, keys, type ApiResult, type ListingDeck } from "../../api/client";
import { Card } from "../../design/Card";
import { Tabs } from "../../design/Tabs";
import { AroundBoston } from "../../features/market/AroundBoston";
import { MatchOverlay } from "../../features/swipe/MatchOverlay";
import { SwipeDeck } from "../../features/swipe/SwipeDeck";
import { useSession } from "../../session/SessionProvider";
import { setParams } from "../../session/url";
import { PersonaCard } from "../PersonaCard";
import { AudienceForm } from "./AudienceForm";
import { LikesYou } from "./LikesYou";
import { Matches, MATCH_PARAM } from "../../features/deals/Matches";
import { NoMatch } from "./NoMatch";
import { RequestForm } from "./RequestForm";
import { SignUpForm } from "./SignUpForm";
import { VerifyPanel } from "../VerifyPanel";
import "../shared.css";
import "./Subletter.css";

export const TABS = [
  { key: "swipe", label: "Swipe" },
  { key: "likes", label: "Likes you" },
  { key: "matches", label: "Matches" },
  { key: "around", label: "Around Boston" },
] as const;

/** A verified subletter with a request: the four tabs, the match overlay. */
function Home({ userId, personaKey }: { userId: number; personaKey: string | null }) {
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const request = useQuery({ queryKey: keys.request(userId), queryFn: () => api.request(userId) });
  const likes = useQuery({ queryKey: keys.likesYou(userId), queryFn: () => api.likesYou(userId) });
  const matches = useQuery({ queryKey: keys.matches(userId), queryFn: () => api.matches(userId) });
  const around = useQuery({ queryKey: keys.aroundBoston(userId), queryFn: () => api.aroundBoston(userId) });
  const queryClient = useQueryClient();
  const user = useQuery({ queryKey: keys.user(userId), queryFn: () => api.user(userId) });

  // A match made in another window (the household liked back) gets a banner here; one made in this
  // window gets the overlay instead (root step 7 decision 4, web 5.3).
  const { news, banner, onMatch, closeNews, closeBanner } = useMatchNews(matches.isFetchedAfterMount ? matches.data : undefined);
  const reasons = options.data?.pass_reasons ?? [];
  const toAround = useCallback(() => setParams({ tab: "around" }), []);
  const empty = useCallback(
    (deck: ListingDeck) => <NoMatch userId={userId} deck={deck} request={request.data ?? null} onAroundBoston={toAround} />,
    [userId, request.data, toAround],
  );

  if (request.isFetched && request.data === null) {
    return (
      <RequestForm
        userId={userId}
        personaKey={personaKey}
        onSaved={() => {
          void queryClient.invalidateQueries({ queryKey: keys.request(userId) });
          void queryClient.invalidateQueries({ queryKey: keys.deck(userId) });
        }}
      />
    );
  }
  const openMatches = (matches.data ?? []).filter((m) => m.open).length;
  const tabs = TABS.map((t) => ({
    ...t,
    count: t.key === "likes" ? likes.data?.length : t.key === "matches" ? openMatches : t.key === "around" ? around.data?.count : undefined,
  }));
  return (
    <>
      {banner && (
        <MatchBanner
          text={`${banner.other} liked you back for the room in ${banner.place}.`}
          onOpenChat={() => {
            setParams({ tab: "matches", [MATCH_PARAM]: String(banner.matchId) });
            closeBanner();
          }}
          onClose={closeBanner}
        />
      )}
      <Tabs tabs={tabs} label="Subletter">
        {(active) =>
          active === "likes" ? (
            <LikesYou userId={userId} reasons={reasons} onMatch={onMatch} />
          ) : active === "matches" ? (
            <Matches userId={userId} personaKey={personaKey} />
          ) : active === "around" ? (
            <AroundBoston userId={userId} />
          ) : (
            <SwipeDeck
              userId={userId}
              reasons={reasons}
              noteMax={options.data?.like_note_max_chars ?? 140}
              noteDefault={(personaKey && demo.data?.like_note[personaKey]) || ""}
              onMatch={onMatch}
              paused={news !== null}
              empty={empty}
            />
          )
        }
      </Tabs>
      <AnimatePresence>
        {news && (
          <MatchOverlay
            me={user.data?.name ?? "You"}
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
 * The subletter window (web/CLAUDE.md 6.2, root 14.3): the **New audience profile** form (L2–L3), a
 * cast member's sign-up (MAIN, F1), the school-email retry, a missing request, and then **Swipe ·
 * Likes you · Matches · Around Boston**. Everything shown comes from `core/` through the API;
 * nothing is decided here.
 */
export function SubletterWindow() {
  const session = useSession();
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  // The last school check per account in this window, so the retry panel can say why it failed.
  const [checks, setChecks] = useState<Record<number, ApiResult>>({});
  const queryClient = useQueryClient();
  const userId = session?.userId ?? null;
  const user = useQuery({ queryKey: keys.user(userId ?? 0), queryFn: () => api.user(userId ?? 0), enabled: userId !== null });
  const demo = useQuery({ queryKey: keys.demoValues, queryFn: api.demoValues });
  const options = useQuery({ queryKey: keys.formOptions, queryFn: api.formOptions });
  const generation = health.data?.top?.generation ?? "";

  const created = useCallback(
    (id: number, check: ApiResult) => {
      setChecks((c) => ({ ...c, [id]: check }));
      void queryClient.invalidateQueries({ queryKey: keys.user(id) });
      session?.setPersona(`user:${id}`);
    },
    [queryClient, session],
  );

  if (!session) return null;
  const persona = session.persona;
  if (persona === "new_audience") return <AudienceForm key={generation} onCreated={created} />;
  if (persona?.startsWith("signup:")) {
    const key = persona.slice("signup:".length);
    return <SignUpForm key={`${generation}:${key}`} personaKey={key} label={session.label} onSignedUp={created} />;
  }
  const u = user.data;
  const ready = userId !== null && u && u.id === userId && u.role === "subletter";
  let body = null;
  if (ready && !u.verified) {
    const retry = (u.persona_key ? demo.data?.retry_email[u.persona_key] : undefined) || (u.is_audience ? options.data?.audience_default_email : undefined) || u.email;
    body = (
      <VerifyPanel
        key={`${generation}:${u.id}`}
        user={u}
        retryEmail={retry}
        last={checks[u.id] ?? null}
        onChecked={(result) => setChecks((c) => ({ ...c, [u.id]: result }))}
      />
    );
  } else if (ready) {
    body = <Home key={`${generation}:${u.id}`} userId={u.id} personaKey={u.persona_key} />;
  }
  return (
    <div className="subletter">
      <PersonaCard compact={Boolean(ready && u.verified)} />
      {body ?? (userId !== null && !user.isError ? <Card aria-busy="true">Loading…</Card> : null)}
    </div>
  );
}
