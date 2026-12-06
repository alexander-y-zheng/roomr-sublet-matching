import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../src/App";
import type { Health, TopBar } from "../src/api/client";
import { NO_SCENARIO } from "../src/design/TopBar";

const LIVE: TopBar = {
  scenario: "LIVE",
  now: "2026-12-08T09:00:00",
  mode_label: "Ranked by: hybrid model",
  generation: "abc",
  suggestions: { sublessor: null, subletter: "new_audience", landlord: "user:3" },
  contrast: null,
  audience_user_id: null,
  contrast_pick: null,
};

function renderApp(search: string) {
  window.history.replaceState(null, "", `/${search}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

function health(top: TopBar): Health {
  return { ok: true, message: "Ready.", next_step: "", models_problem: null, top };
}

function mockHealth(body: Health | null, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async () => {
    if (body === null) throw new TypeError("Failed to fetch");
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  });
}

describe("S0 top bar from /api/health", () => {
  afterEach(() => window.history.replaceState(null, "", "/"));

  it("shows the scenario, demo clock and ranking mode", async () => {
    const fetchMock = mockHealth(health(LIVE));
    renderApp("?role=admin");
    const status = await screen.findByLabelText("Demo status");
    expect(within(status).getByText("LIVE")).toBeInTheDocument();
    expect(screen.getByText("Tue, Dec 8, 9:00 AM")).toBeInTheDocument();
    expect(screen.getByText("Ranked by: hybrid model")).toBeInTheDocument();
    expect(screen.getByText("Roomr")).toBeInTheDocument();
    expect(screen.getByText("Demo Control")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/api/health", expect.anything());
  });

  it("says no scenario is loaded while none is recorded", async () => {
    mockHealth(health({ ...LIVE, scenario: null }));
    renderApp("?role=subletter");
    expect(await screen.findByText(NO_SCENARIO)).toBeInTheDocument();
    expect(screen.queryByLabelText("Demo status")).not.toBeInTheDocument();
  });

  it("tells the driver when the server can't be reached", async () => {
    mockHealth(null);
    renderApp("?role=landlord");
    expect(await screen.findByRole("alert")).toHaveTextContent("Can't reach the Roomr server.");
  });

  it("says the server answered with an error when it is running but fails", async () => {
    mockHealth(health(LIVE), 500);
    renderApp("?role=landlord");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong on our side (status 500).");
    expect(alert).not.toHaveTextContent("Can't reach");
  });

  it("S1 shows an unusable database with the command that rebuilds it", async () => {
    mockHealth({
      ok: false,
      message: "This database was built by an older version of the app.",
      next_step: "Rebuild it: python -m seed.reset --scenario LIVE",
      models_problem: null,
      top: null,
    });
    renderApp("?role=sublessor");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This database was built by an older version of the app.");
    expect(alert).toHaveTextContent("Rebuild it: python -m seed.reset --scenario LIVE");
    expect(screen.queryByLabelText("Demo status")).not.toBeInTheDocument();
  });

  it("offers the four windows when the URL names no role", () => {
    mockHealth(health(LIVE));
    renderApp("");
    for (const name of ["Subletter", "Sublessor", "Landlord", "Demo Control"]) {
      expect(screen.getByRole("link", { name })).toBeInTheDocument();
    }
    expect(screen.getByRole("link", { name: "Landlord" })).toHaveAttribute("href", "/?role=landlord");
  });
});
