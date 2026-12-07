import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

/** How many recent announcements stay in the region (older ones are dropped, never re-read). */
const KEEP = 3;

const AnnouncerContext = createContext<(text: string) => void>(() => undefined);

/** Say something to screen-reader users without moving focus: `useAnnounce()("Liked the room in
 * Allston.")`. */
export function useAnnounce(): (text: string) => void {
  return useContext(AnnouncerContext);
}

let nextId = 1;

/**
 * The window's polite live region (S9, web/CLAUDE.md 11): swipe results ("Liked the room in
 * Allston.", "It's a match with Maya!") and the next card are added as new lines, so two in a row
 * are both read and the same text twice is read twice. Toasts keep their own polite status region
 * (`ToastProvider`), so a notification is read once, there. Visually hidden.
 */
export function AnnouncerProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; text: string }[]>([]);
  const announce = useCallback((text: string) => {
    const item = { id: nextId++, text };
    setItems((list) => [...list, item].slice(-KEEP));
  }, []);
  return (
    <AnnouncerContext.Provider value={announce}>
      {children}
      <div className="visually-hidden" role="log" aria-live="polite" aria-relevant="additions" aria-label="Announcements">
        {items.map((item) => (
          <p key={item.id}>{item.text}</p>
        ))}
      </div>
    </AnnouncerContext.Provider>
  );
}
