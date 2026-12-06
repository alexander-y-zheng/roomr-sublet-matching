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

/** "$1,300" (whole dollars; every rent and budget in the demo is whole). */
export function formatMoney(amount: number): string {
  return `$${Math.round(amount).toLocaleString("en-US")}`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function parts(iso: string): [number, number, number] | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return match ? [Number(match[1]), Number(match[2]), Number(match[3])] : null;
}

/** "Jan 4, 2027" for a date ("2027-01-04"), read from its parts so no time zone shifts it. */
export function formatDate(iso: string): string {
  const p = parts(iso);
  return p ? `${MONTHS[p[1] - 1]} ${p[2]}, ${p[0]}` : iso;
}

/** "Jan 4 to Jun 26, 2027", or "Dec 23, 2026 to Jul 1, 2027" across a year (the Streamlit `dates`). */
export function formatDateRange(start: string, end: string): string {
  const a = parts(start);
  const b = parts(end);
  if (!a || !b) return `${start} to ${end}`;
  const left = a[0] === b[0] ? `${MONTHS[a[1] - 1]} ${a[2]}` : formatDate(start);
  return `${left} to ${formatDate(end)}`;
}

/** "1 room", "2 rooms". */
export function plural(n: number, word: string, many = `${word}s`): string {
  return `${n.toLocaleString("en-US")} ${n === 1 ? word : many}`;
}
