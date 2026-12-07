import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NewRow, NewRows } from "../../design/NewRow";
import { Bell } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { api, keys, type Note } from "../../api/client";
import { useLiveChange } from "../../api/LiveProvider";
import { PopoverPanel, useDismiss } from "../../design/Popover";
import { useToast } from "../../design/Toast";
import { formatDemoClock } from "../../format";
import { isHeldBack } from "./holdBack";
import "../../design/Popover.css";
import "./NotificationCenter.css";

/**
 * The bell and the notification toasts for the acting persona (web/CLAUDE.md 5.3 and 6.1).
 *
 * The live stream lists each new event's notify ids (S1). An event addressed to this persona is
 * noted as pending before the cache refetches; when the refetched notifications contain it, it
 * slides in as a toast with the server's own text (`queries.notifications`) and counts as new on
 * the bell. A scenario load is never news (its changes carry no events). The bell lists the latest
 * 20; opening it clears the new count and the toasts (they would cover the list). The top bar keys it by the persona, so another persona
 * starts with a fresh state.
 */
export function NotificationCenter({ userId }: { userId: number }) {
  const queryClient = useQueryClient();
  const { push, clear } = useToast();
  const notes = useQuery({ queryKey: keys.notifications(userId), queryFn: () => api.notifications(userId) });
  const pending = useRef(new Set<number>());
  const shown = useRef(new Set<number>());
  const [unread, setUnread] = useState<ReadonlySet<number>>(() => new Set());
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const panelId = useId();
  useDismiss(open, root, () => setOpen(false));

  const flush = useCallback(
    (list: Note[]) => {
      const fresh = [...list].reverse().filter((n) => pending.current.has(n.id) && !shown.current.has(n.id));
      if (fresh.length === 0) return;
      const news: Note[] = [];
      for (const note of fresh) {
        pending.current.delete(note.id);
        shown.current.add(note.id);
        // The window already shows this news itself (the match overlay, S5): no toast, not new.
        if (isHeldBack(note.kind)) continue;
        news.push(note);
        push({ title: note.text, kind: "notification", tone: "sky" });
      }
      setUnread((u) => (news.length > 0 ? new Set([...u, ...news.map((n) => n.id)]) : u));
    },
    [push],
  );

  useEffect(() => {
    // Another persona (the top bar keys this component by it): the last one's notices go, also when
    // the next persona is a sign-up form with no bell (review round 5).
    clear("notification");
    return () => clear("notification");
  }, [clear]);

  const generation = useRef<string | null | undefined>(undefined);
  useLiveChange((change) => {
    const newGeneration = generation.current !== undefined && change.generation !== generation.current;
    generation.current = change.generation;
    if (change.reset || newGeneration) {
      pending.current.clear();
      shown.current.clear();
      setUnread(new Set());
      clear("notification");
      return;
    }
    for (const event of change.events) {
      if (event.notify.includes(userId)) pending.current.add(event.id);
    }
    const cached = queryClient.getQueryData<Note[]>(keys.notifications(userId));
    if (cached) flush(cached);
  });

  useEffect(() => {
    if (notes.data) flush(notes.data);
  }, [notes.data, flush]);

  const count = unread.size;
  const list = notes.data ?? [];
  return (
    <div className="bell" ref={root}>
      <button
        type="button"
        className="bell__button"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={count ? `Notifications, ${count} new` : "Notifications"}
        onClick={() => {
          if (!open) clear(); // the list repeats them, and a toast would cover it
          setOpen((o) => !o);
          setUnread(new Set());
        }}
      >
        <Bell aria-hidden="true" />
        {count > 0 && (
          <span className="bell__count" aria-hidden="true">
            {count}
          </span>
        )}
      </button>
      {open && (
        <PopoverPanel id={panelId} label="Notifications" align="end">
          <h2 className="bell__title">Notifications</h2>
          {list.length === 0 ? (
            <p className="bell__empty">Nothing yet. Notices from the other windows show up here.</p>
          ) : (
            <ul className="bell__list">
              <NewRows>
                {list.map((note) => (
                  <NewRow key={note.id} className="bell__item">
                    <p className="bell__text">{note.text}</p>
                    <p className="bell__at">{formatDemoClock(note.at)}</p>
                  </NewRow>
                ))}
              </NewRows>
            </ul>
          )}
        </PopoverPanel>
      )}
    </div>
  );
}
