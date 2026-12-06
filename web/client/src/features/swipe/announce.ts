import { useCallback, useEffect, useRef } from "react";
import { useAnnounce } from "../../design/Announcer";

/**
 * Swipe results for screen readers (S9): `said(text)` announces the result of a committed swipe at
 * once; when the re-ranked deck's next card arrives (`waiting` turns false), the hook announces it
 * (`next`, or `empty` when the deck ran out). `cancel()` drops the pending "next" when the server
 * refused and the card came back.
 */
export function useSwipeAnnouncer(topKey: number | null, waiting: boolean, next: string | null, empty: string) {
  const announce = useAnnounce();
  const pending = useRef(false);
  const latest = useRef({ next, empty, waiting });
  useEffect(() => {
    latest.current = { next, empty, waiting };
  });
  const sayNext = useCallback(() => {
    announce(latest.current.next ? `Next: ${latest.current.next}.` : latest.current.empty);
  }, [announce]);
  useEffect(() => {
    if (!pending.current || waiting) return;
    pending.current = false;
    sayNext();
  }, [topKey, waiting, sayNext]);
  const said = useCallback(
    (text: string) => {
      announce(text);
      // The re-ranked deck can arrive (live refresh) before the swipe's own answer does.
      if (latest.current.waiting) pending.current = true;
      else sayNext();
    },
    [announce, sayNext],
  );
  const cancel = useCallback(() => {
    pending.current = false;
  }, []);
  return { said, cancel };
}
