import { PartyPopper } from "lucide-react";
import { useCallback, useState } from "react";
import type { Match } from "../../api/client";
import { Button } from "../../design/Button";

export interface MatchNews {
  matchId: number;
  other: string;
  place: string;
}

/**
 * Who hears about a new match, and how (root step 7 decision 4, web/CLAUDE.md 5.3): the window that
 * made the match shows the overlay (`news`, set through `onMatch`); a match made in the other window
 * (the other side liked back) shows a banner here (`banner`). The matches this window saw first are
 * old news; a match this window made never also gets a banner.
 */
export function useMatchNews(list: Match[] | undefined) {
  const [news, setNews] = useState<MatchNews | null>(null);
  const [seen, setSeen] = useState<ReadonlySet<number> | null>(null);
  const [own, setOwn] = useState<ReadonlySet<number>>(() => new Set());
  const [banner, setBanner] = useState<MatchNews | null>(null);
  // React's "adjust state while rendering" pattern (no effect, no stale paint).
  if (list && seen === null) setSeen(new Set(list.map((m) => m.id)));
  if (list && seen !== null) {
    const fresh = list.filter((m) => !seen.has(m.id) && !own.has(m.id));
    if (fresh.length > 0) {
      setSeen(new Set([...seen, ...fresh.map((m) => m.id)]));
      const made = fresh.find((m) => m.status !== "cancelled" && m.id !== news?.matchId);
      if (made) setBanner({ matchId: made.id, other: made.other_name, place: made.neighborhood });
    }
  }
  const onMatch = useCallback((m: MatchNews) => {
    setNews(m);
    setOwn((mine) => new Set([...mine, m.matchId]));
    setBanner((b) => (b?.matchId === m.matchId ? null : b));
  }, []);
  const closeNews = useCallback(() => setNews(null), []);
  const closeBanner = useCallback(() => setBanner(null), []);
  return { news, banner, onMatch, closeNews, closeBanner };
}

interface Props {
  /** What happened, after "It's a match!" ("Maya liked you back for the room in Mission Hill."). */
  text: string;
  onOpenChat: () => void;
  onClose: () => void;
}

/** "It's a match!" in the window that didn't make the match: **Open chat** / **OK**. */
export function MatchBanner({ text, onOpenChat, onClose }: Props) {
  return (
    <div className="match-banner" role="status">
      <PartyPopper aria-hidden="true" />
      <p className="match-banner__text">
        <strong>It&apos;s a match!</strong> {text} Chat is open in Matches.
      </p>
      <div className="match-banner__actions">
        <Button size="sm" onClick={onOpenChat}>
          Open chat
        </Button>
        <Button size="sm" variant="ghost" onClick={onClose}>
          OK
        </Button>
      </div>
    </div>
  );
}
