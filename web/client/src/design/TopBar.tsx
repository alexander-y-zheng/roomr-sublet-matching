import type { Health } from "../api/client";
import { formatDemoClock } from "../format";
import { ROLE_LABELS, type Role } from "../role";
import "./TopBar.css";

export const NO_SCENARIO = "No scenario is loaded yet, or one is loading right now.";

interface Props {
  role: Role | null;
  data: Health | undefined;
  /** Set when /api/health failed: `status` is null when the server couldn't be reached at all. */
  error: { status: number | null } | null;
}

/** The slim bar on every window (web/CLAUDE.md sections 5.2 and 6.1): the Roomr wordmark, the
 * window's role, and the scenario, demo clock and ranking mode from /api/health. A database the
 * server can't use (for example one built by an older schema) shows what happened and the next
 * step instead (R-UX-01). */
export function TopBar({ role, data, error }: Props) {
  const top = data?.top;
  return (
    <header className="topbar">
      <div className="topbar__brand">
        <p className="topbar__wordmark">Roomr</p>
        {role && <span className="topbar__role">{ROLE_LABELS[role]}</span>}
      </div>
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
    </header>
  );
}
