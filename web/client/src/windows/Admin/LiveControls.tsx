import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { useState } from "react";
import { api, keys, type AudienceStatus, type RankRow, type Ranking } from "../../api/client";
import { Badge } from "../../design/Badge";
import { Button } from "../../design/Button";
import { Card } from "../../design/Card";
import { Refusal } from "../../design/Refusal";
import { useReduceMotion } from "../../design/motion";
import { plural } from "../../format";
import { useAction } from "./useAction";

/** "Contrast pair picked. ..." (the Streamlit backup's wording, root 14.5): a pick always moves the
 * sublessor and landlord windows to A's people, even when it picks the same pair again. */
export const PICKED_TEXT = "Contrast pair picked. The sublessor and landlord windows switch to A's people within about 2 seconds.";

/** A room's move between the two columns, seen from "Now" (the Streamlit `move_text`). */
export function moveText(row: RankRow): string {
  if (row.other_rank === row.rank) return "same place";
  return `${row.other_rank > row.rank ? "▲" : "▼"} was #${row.other_rank}`;
}

const ROW_REM = 3; // one ranking row's height, for the open animation's starting offsets

/**
 * **Show ranking before/after swipes** (L6, root 14.5; step 8 follow-up A): the rooms still in the
 * deck, ranked at 0 swipes (content only) and now. Both columns rank the same rooms, so the moves are
 * what the swipes changed. On open, the "Now" rows start at their 0-swipe places and slide to their
 * new ones (web 6.5); under reduced motion they only fade in.
 */
export function RankingTable({ ranking, swipes, tags }: { ranking: Ranking; swipes: number; tags: ReadonlyMap<number, string> }) {
  const reduce = useReduceMotion();
  const column = (title: string, rows: RankRow[], now: boolean) => (
    <div className="ranking__col">
      <h4 className="ranking__title">{title}</h4>
      {rows.length === 0 ? (
        <p className="admin__muted">No rooms left in the deck.</p>
      ) : (
        <ol className="ranking__list" aria-label={title}>
          {rows.map((row) => {
            const shift = Math.min(row.other_rank - row.rank, 6);
            const animate = now && !reduce && shift !== 0;
            const tag = tags.get(row.listing_id);
            const move = now ? moveText(row) : null;
            return (
              <motion.li
                key={row.listing_id}
                className="ranking__row"
                initial={now ? { y: animate ? `${shift * ROW_REM}rem` : 0, opacity: row.other_rank > rows.length ? 0 : 1 } : false}
                animate={{ y: 0, opacity: 1 }}
                transition={{ delay: 0.25, duration: animate ? 0.8 : 0.3, ease: "easeInOut" }}
                aria-label={`#${row.rank} ${row.neighborhood}${tag ? ` (${tag})` : ""}, ${row.match_pct}% match${move ? `, ${move}` : ""}`}
              >
                <span className="ranking__rank">#{row.rank}</span>
                <span className="ranking__place">
                  {row.neighborhood}
                  {tag && <span className="ranking__tag"> ({tag})</span>}
                </span>
                <span className="ranking__pct">{row.match_pct}%</span>
                {move && (
                  <span className={`ranking__move ranking__move--${row.other_rank > row.rank ? "up" : row.other_rank < row.rank ? "down" : "same"}`}>
                    {move}
                  </span>
                )}
              </motion.li>
            );
          })}
        </ol>
      )}
    </div>
  );
  const n = ranking.left_out;
  return (
    <div className="ranking" role="group" aria-label="Ranking before and after swipes">
      <Badge tone="neutral">All synthetic</Badge>
      <div className="ranking__cols">
        {column("At 0 swipes", ranking.before, false)}
        {column(`Now, after ${plural(swipes, "swipe")}`, ranking.now, true)}
      </div>
      <p className="admin__caption">
        Both columns rank the rooms still in the deck. {plural(n, "room")} already swiped {n === 1 ? "is" : "are"} left out.
      </p>
    </div>
  );
}

function ContrastPanel() {
  const pair = useQuery({ queryKey: keys.contrast, queryFn: api.contrast });
  const p = pair.data;
  if (!p) return null;
  return (
    <div className="contrast" role="group" aria-label="Contrast pair">
      <p className="contrast__summary">
        <strong>{p.summary}</strong> · gap {p.gap_points} points <Badge tone="neutral">All synthetic</Badge>
      </p>
      <p className="contrast__rooms">
        A: {p.a_room}
        <br />
        B: {p.b_room}
        {p.b_rank ? (
          <>
            <br />
            B's household ranks the profile #{p.b_rank} of {p.b_of}.
          </>
        ) : null}
      </p>
      {p.warning && (
        <p className="contrast__warning" role="note">
          <Badge tone="amber">Small gap</Badge> {p.warning}
        </p>
      )}
      <p className="admin__caption">
        The sublessor window acts as A's sublessor and the landlord window as A's landlord ({p.a_landlord ?? "none"}); the
        sublessor window's A/B buttons switch between the two rooms.
      </p>
    </div>
  );
}

function audienceLine(audience: AudienceStatus | null | undefined): string {
  if (!audience) return "No audience profile yet: create one in the subletter window (New audience profile), or load LIVE_BACKUP.";
  return `Audience profile: ${audience.name} · ${plural(audience.n_swipes, "swipe")}`;
}

/** Live controls (L6, L7; root 14.5): **Pick contrast pair** and **Show ranking before/after swipes**
 * for the audience profile. */
export function LiveControls({ actor, contrast }: { actor: number | null; contrast: { a_listing_id: number; b_listing_id: number } | null }) {
  const audience = useQuery({ queryKey: keys.audience, queryFn: api.audience });
  const a = audience.data ?? null;
  const ready = Boolean(a?.ready);
  const [showing, setShowing] = useState(false);
  const ranking = useQuery({
    queryKey: keys.ranking(a?.user_id ?? 0),
    queryFn: () => api.ranking(a?.user_id ?? 0),
    enabled: showing && ready && a !== null,
  });
  const pick = useAction((id: number) => api.pickContrast(id, actor), (r) => (r.ok ? PICKED_TEXT : r.message));
  const tags = new Map<number, string>();
  if (contrast) {
    tags.set(contrast.a_listing_id, "A");
    tags.set(contrast.b_listing_id, "B");
  }

  return (
    <Card className="admin__card" aria-labelledby="live-title">
      <h2 id="live-title" className="admin__heading">
        Live controls
      </h2>
      <p className={a ? "admin__line" : "admin__muted"}>{audience.isPending ? "Loading…" : audienceLine(a)}</p>
      {a && !ready && <p className="admin__caption">The profile needs a verified school email and a request before it can be compared.</p>}
      <div className="admin__actions">
        <Button disabled={!ready} busy={pick.busy} onClick={() => a && pick.run(a.user_id)}>
          Pick contrast pair
        </Button>
        <Button variant="secondary" disabled={!ready} aria-expanded={showing && ready} onClick={() => setShowing((s) => !s)}>
          {showing && ready ? "Hide ranking before/after swipes" : "Show ranking before/after swipes"}
        </Button>
      </div>
      {pick.refusal && <Refusal message={pick.refusal.message} nextStep={pick.refusal.next_step} onDismiss={pick.dismiss} />}
      <ContrastPanel />
      {showing && ready && a && (
        ranking.data ? (
          <RankingTable ranking={ranking.data} swipes={a.n_swipes} tags={tags} />
        ) : ranking.isError ? (
          <Refusal message="Couldn't rank the audience profile's deck." nextStep="Try again, or reload the window." />
        ) : (
          <p className="admin__muted">Ranking…</p>
        )
      )}
    </Card>
  );
}
