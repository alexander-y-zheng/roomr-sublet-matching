import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "./api/client";
import { useLiveSync } from "./api/useLiveSync";
import { TopBar } from "./design/TopBar";
import { ROLE_LABELS, ROLES, roleFromSearch } from "./role";
import "./App.css";

export function App() {
  const role = roleFromSearch(window.location.search);
  useLiveSync();
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });

  return (
    <div className="app">
      <TopBar
        role={role}
        data={health.data}
        error={health.isError ? { status: health.error instanceof ApiError ? health.error.status : null } : null}
      />
      <main className="app__main">
        <section className="app__card">
          {role ? (
            <>
              <h1>{ROLE_LABELS[role]} window</h1>
              <p>This window is being rebuilt in React. Its controls arrive in a later section.</p>
            </>
          ) : (
            <>
              <h1>Open a window</h1>
              <p>Pick the window for this browser tab. Tile three side by side and keep Demo Control in its own tab.</p>
              <ul className="app__windows">
                {ROLES.map((r) => (
                  <li key={r}>
                    <a href={`/?role=${r}`}>{ROLE_LABELS[r]}</a>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </main>
      <footer className="app__footer">All users and listings are synthetic.</footer>
    </div>
  );
}
