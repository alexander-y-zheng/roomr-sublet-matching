import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { ZoomIn } from "lucide-react";
import { api, keys, type Health, type PersonaOption } from "../api/client";
import { NotificationCenter } from "../features/notifications/NotificationCenter";
import { SyntheticBadge } from "./Badge";
import { formatDemoClock } from "../format";
import { ROLE_LABELS, type Role } from "../role";
import { useSession, type Session } from "../session/SessionProvider";
import { setParams, useSearchParam } from "../session/url";
import { Wordmark } from "./Wordmark";
import "./TopBar.css";

export const NO_SCENARIO = "No scenario is loaded yet, or one is loading right now.";

interface Props {
  role: Role | null;
  data: Health | undefined;
  /** Set when /api/health failed: `status` is null when the server couldn't be reached at all. */
  error: { status: number | null } | null;
}

const GROUP_LABELS: Record<string, string> = {
  new: "New",
  cast: "Cast",
  audience: "Audience",
  other: "Others",
  background: "Background (synthetic)",
};

function groups(options: PersonaOption[]): [string, PersonaOption[]][] {
  const out = new Map<string, PersonaOption[]>();
  for (const option of options) out.set(option.group, [...(out.get(option.group) ?? []), option]);
  return [...out.entries()];
}

/** "Acting as" (web/CLAUDE.md 4.2 and 6.1): this window's persona; a pick is pinned in the URL. */
function ActingAs({ session }: { session: Session }) {
  if (session.options.length === 0) return null;
  return (
    <label className="topbar__acting">
      <span className="topbar__acting-label">Acting as</span>
      <select
        className="topbar__select"
        value={session.persona ?? ""}
        onChange={(event) => session.setPersona(event.target.value)}
      >
        {groups(session.options).map(([group, options]) => (
          <optgroup key={group} label={GROUP_LABELS[group] ?? group}>
            {options.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </label>
  );
}

/** The sublessor window's **View as strong match (A)** / **View as weak match (B)** (web 6.1, root
 * 14.1), shown whenever a contrast pair exists. */
function ContrastButtons({ session }: { session: Session }) {
  const pair = useQuery({ queryKey: keys.contrastPeople, queryFn: api.contrastPeople });
  const people = pair.data;
  if (!people) return null;
  const choices = [
    { label: "View as strong match (A)", value: `user:${people.a_sublessor_id}` },
    { label: "View as weak match (B)", value: `user:${people.b_sublessor_id}` },
  ];
  return (
    <div className="topbar__contrast" role="group" aria-label="Contrast pair">
      {choices.map((c) => (
        <button
          key={c.value}
          type="button"
          className="topbar__pill"
          aria-pressed={session.persona === c.value}
          onClick={() => session.setPersona(c.value)}
        >
          {c.label}
        </button>
      ))}
    </div>
  );
}

/** Presenter zoom (web/CLAUDE.md 5.2): the root font size times 1.25, kept in this window's URL. */
function ZoomToggle() {
  const on = useSearchParam("zoom") === "1";
  return (
    <button
      type="button"
      className="topbar__pill topbar__zoom"
      title="Presenter zoom"
      aria-pressed={on}
      onClick={() => setParams({ zoom: on ? null : "1" })}
    >
      <ZoomIn aria-hidden="true" />
      <span>Presenter zoom</span>
    </button>
  );
}

/** The slim bar on every window (web/CLAUDE.md sections 5.2 and 6.1): the Roomr wordmark, the
 * window's role, Presenter zoom, the bell and "Acting as", and the scenario, demo clock and
 * ranking mode from /api/health. A database the server can't use (for example one built by an
 * older schema) shows what happened and the next step instead (R-UX-01). */
export function TopBar({ role, data, error }: Props) {
  const session = useSession();
  const top = data?.top;
  const ready = !error && data?.ok && top?.scenario;
  const bar = useRef<HTMLElement>(null);
  const pair = useQuery({ queryKey: keys.contrastPeople, queryFn: api.contrastPeople, enabled: role === "sublessor" });
  // View as strong match (A) / weak match (B) are "always visible" (web 6.1): with a pair, the
  // sublessor's bar stays sticky even below 760 px (review round 2).
  const keep = role === "sublessor" && Boolean(pair.data);
  useEffect(() => {
    // The toast stack starts below the bar (--topbar-h), whatever its height at this width and zoom.
    const element = bar.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      document.documentElement.style.setProperty("--topbar-h", `${element.getBoundingClientRect().height}px`);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return (
    <header className={keep ? "topbar topbar--keep" : "topbar"} ref={bar}>
      <div className="topbar__row">
        <div className="topbar__brand">
          <Wordmark />
          {role && <span className="topbar__role">{ROLE_LABELS[role]}</span>}
        </div>
        <div className="topbar__tools">
          <ZoomToggle />
          {ready && session?.userId != null ? (
            <NotificationCenter key={session.userId} userId={session.userId} />
          ) : (
            role !== null && <span className="topbar__bell-space" aria-hidden="true" />
          )}
        </div>
      </div>
      {ready && session && (session.options.length > 0 || role === "sublessor") && (
        <div className="topbar__row topbar__row--persona">
          <ActingAs session={session} />
          {role === "admin" && session.persona && <SyntheticBadge />}
          {role === "sublessor" && <ContrastButtons session={session} />}
        </div>
      )}
      <div className="topbar__row">
        {error ? (
          <p className="topbar__error" role="alert">
            {error.status === null
              ? "Can't reach the Roomr server. Check that it is running, then reload the window."
              : `Something went wrong on our side (status ${error.status}). Try again, or reload the window.`}
          </p>
        ) : !data ? (
          <p className="topbar__notice">Loading…</p>
        ) : !data.ok || !top ? (
          <p className="topbar__error" role="alert">
            {data.message} {data.next_step}
          </p>
        ) : !top.scenario ? (
          <p className="topbar__notice">{NO_SCENARIO}</p>
        ) : (
          <dl className="topbar__facts" aria-label="Demo status">
            <div className="topbar__fact">
              <dt>Scenario</dt>
              <dd>{top.scenario}</dd>
            </div>
            <div className="topbar__fact">
              <dt>Demo clock</dt>
              <dd>{formatDemoClock(top.now)}</dd>
            </div>
            <div className="topbar__fact">
              <dt className="visually-hidden">Ranking</dt>
              <dd>{top.mode_label}</dd>
            </div>
          </dl>
        )}
      </div>
    </header>
  );
}
