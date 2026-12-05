/** "Tue, Dec 8, 9:00 AM" for a naive demo-clock time ("2026-12-08T09:00:00", Boston local time,
 * root CLAUDE.md section 8). Built from its parts, so the viewer's own time zone never shifts it. */
export function formatDemoClock(iso: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!match) return iso;
  const [, y, mo, d, h, mi] = match.map(Number) as [number, number, number, number, number, number];
  const local = new Date(y, mo - 1, d, h, mi);
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(local);
}
