import { useQuery } from "@tanstack/react-query";
import { MotionConfig } from "framer-motion";
import { useEffect, type MouseEvent } from "react";
import { api, ApiError, keys } from "./api/client";
import { LiveProvider } from "./api/LiveProvider";
import type { LiveDeps } from "./api/live";
import { AnnouncerProvider } from "./design/Announcer";
import { Card } from "./design/Card";
import { Footer } from "./design/Footer";
import { ToastProvider } from "./design/Toast";
import { TopBar } from "./design/TopBar";
import { PhotoCredits } from "./features/credits/PhotoCredits";
import { DesignSheet } from "./features/design-sheet/DesignSheet";
import { parseRole, ROLE_LABELS, ROLES, type Role } from "./role";
import { SessionProvider } from "./session/SessionProvider";
import { useSearchParam } from "./session/url";
import { RoleWindow } from "./windows/RoleWindow";
import "./App.css";

function WindowPicker() {
  return (
    <Card>
      <h1>Open a window</h1>
      <p>Pick the window for this browser tab. Tile three side by side and keep Demo Control in its own tab.</p>
      <ul className="app__windows">
        {ROLES.map((r) => (
          <li key={r}>
            <a href={`/?role=${r}`}>{ROLE_LABELS[r]}</a>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** "Skip to main content" moves focus without touching the URL (the window's state lives in its query
 * string, and a #main hash would add a Back-button step). */
function skipToMain(event: MouseEvent<HTMLAnchorElement>) {
  event.preventDefault();
  document.getElementById("main")?.focus();
}

function Shell({ role }: { role: Role | null }) {
  const page = useSearchParam("page");
  const health = useQuery({ queryKey: keys.health, queryFn: api.health });
  const scenarioReady = Boolean(health.data?.ok && health.data.top?.scenario);
  return (
    <div className="app">
      <a className="skip-link" href="#main" onClick={skipToMain}>
        Skip to main content
      </a>
      <TopBar
        role={role}
        data={health.data}
        error={health.isError ? { status: health.error instanceof ApiError ? health.error.status : null } : null}
      />
      <main className="app__main" id="main" tabIndex={-1}>
        {page === "credits" ? (
          <PhotoCredits />
        ) : page === "design" ? (
          <DesignSheet />
        ) : role ? (
          <RoleWindow role={role} scenarioReady={scenarioReady} />
        ) : (
          <WindowPicker />
        )}
      </main>
      <Footer />
    </div>
  );
}

/** Presenter zoom (web/CLAUDE.md 5.2): `zoom=1` in this window's URL scales the root font size. */
function usePresenterZoom() {
  const zoom = useSearchParam("zoom") === "1";
  useEffect(() => {
    document.documentElement.classList.toggle("presenter-zoom", zoom);
  }, [zoom]);
}

/**
 * One window of the demo (web/CLAUDE.md section 4.2). The role comes from `?role=`; each role
 * window acts as its own persona (`SessionProvider`). Every cached read refetches when the live
 * stream reports a change (`LiveProvider`), toasts stack top-right (`ToastProvider`), and every
 * animation follows the viewer's reduced-motion setting (`MotionConfig reducedMotion="user"`,
 * plus the CSS rule in tokens.css).
 */
export function App({ liveDeps }: { liveDeps?: LiveDeps }) {
  const role = parseRole(useSearchParam("role"));
  usePresenterZoom();
  return (
    <MotionConfig reducedMotion="user">
      <LiveProvider deps={liveDeps}>
        <ToastProvider>
          <AnnouncerProvider>
            {role ? (
              <SessionProvider role={role}>
                <Shell role={role} />
              </SessionProvider>
            ) : (
              <Shell role={null} />
            )}
          </AnnouncerProvider>
        </ToastProvider>
      </LiveProvider>
    </MotionConfig>
  );
}
