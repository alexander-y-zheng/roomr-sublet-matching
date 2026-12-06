/** The Roomr mark (web/CLAUDE.md 5.2): a cream house with a heart for a door, on a coral tile. The
 * same drawing is the favicon (`public/favicon.svg`). Decorative: the word next to it is the name. */
export function RoomrMark({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <rect width="64" height="64" rx="16" fill="var(--coral)" />
      <path d="M13 30.5 32 14l19 16.5V48a4 4 0 0 1-4 4H17a4 4 0 0 1-4-4Z" fill="var(--bg)" />
      <path d="M32 46c-7-5-9-8.5-9-11a4.5 4.5 0 0 1 9-1.2 4.5 4.5 0 0 1 9 1.2c0 2.5-2 6-9 11Z" fill="var(--terracotta)" />
    </svg>
  );
}

/** The wordmark in the top bar: the mark and "Roomr" in Fraunces. */
export function Wordmark() {
  return (
    <p className="wordmark">
      <RoomrMark className="wordmark__mark" />
      Roomr
    </p>
  );
}
