import type { TopBar as TopBarData } from "../api/client";
import { formatDemoClock } from "../format";
import { ROLE_LABELS, type Role } from "../role";
import "./TopBar.css";

export const NO_SCENARIO = "No scenario is loaded yet, or one is loading right now.";

interface Props {
  role: Role | null;
  data: TopBarData | undefined;
  error: boolean;
}

/** The slim bar on every window (web/CLAUDE.md sections 5.2 and 6.1): the Roomr wordmark, the
 * window's role, and the scenario, demo clock and ranking mode from /api/health. */
export function TopBar({ role, data, error }: Props) {
  return (
    <header className="topbar">
      <div className="topbar__brand">
        <p className="topbar__wordmark">Roomr</p>
        {role && <span className="topbar__role">{ROLE_LABELS[role]}</span>}
      </div>
      {error ? (
        <p className="topbar__error" role="alert">
          Can&apos;t reach the Roomr server. Check that it is running, then reload the window.
        </p>
      ) : !data ? (
        <p className="topbar__notice">Loading…</p>
      ) : !data.scenario ? (
        <p className="topbar__notice">{NO_SCENARIO}</p>
      ) : (
        <dl className="topbar__facts" aria-label="Demo status">
          <div className="topbar__fact">
            <dt>Scenario</dt>
            <dd data-testid="scenario">{data.scenario}</dd>
          </div>
          <div className="topbar__fact">
            <dt>Demo clock</dt>
            <dd>{formatDemoClock(data.now)}</dd>
          </div>
          <div className="topbar__fact">
            <dt className="visually-hidden">Ranking</dt>
            <dd>{data.mode_label}</dd>
          </div>
        </dl>
      )}
    </header>
  );
}
