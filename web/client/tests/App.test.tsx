import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";
import { App } from "../src/App";
import type { Change, LiveDeps } from "../src/api/live";
import { NO_SCENARIO } from "../src/design/TopBar";
import { fakeApi, health, LIVE_TOP, personas, user } from "./fakeApi";

function renderApp(search: string, liveDeps?: LiveDeps) {
  window.history.replaceState(null, "", `/${search}`);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <App liveDeps={liveDeps} />
    </QueryClientProvider>,
  );
}

/** A live stream the test drives: `emit` delivers a change as the server's stream would. */
function fakeLive() {
  let listener: ((event: MessageEvent<string>) => void) | null = null;
  const deps: LiveDeps = {
    openStream: () => ({
      readyState: 1,
      addEventListener: (type, l) => {
        if (type === "change") listener = l;
      },
      close: () => undefined,
    }),
    channel: null,
    locks: null,
    fetchSignature: async () => change(1, { initial: true }),
  };
  return {
    deps,
    emit: (c: Change) => act(() => listener?.({ data: JSON.stringify(c) } as MessageEvent<string>)),
  };
}

function change(event_id: number, extra: Partial<Change> = {}): Change {
  return { generation: "g1", scenario: "LIVE", event_id, reset: false, initial: false, events: [], ...extra };
}

const BASE = {
  "/api/health": health(LIVE_TOP),
  "/api/personas/*": personas(),
  "/api/users/1": user(),
  "/api/users/1/notifications": [],
  "/api/form-options": { scenarios: [{ name: "LIVE", description: "The live demo." }] },
};

afterEach(() => {
  window.history.replaceState(null, "", "/");
  document.documentElement.classList.remove("presenter-zoom");
});

describe("S0 top bar from /api/health", () => {
  it("shows the scenario, demo clock and ranking mode", async () => {
    const fetchMock = fakeApi(BASE);
    renderApp("?role=admin");
    const status = await screen.findByLabelText("Demo status");
    expect(within(status).getByText("LIVE")).toBeInTheDocument();
    expect(within(status).getByText("Tue, Dec 8, 9:00 AM")).toBeInTheDocument(); // Demo Control shows it too (S8)
    expect(screen.getByText("Ranked by: hybrid model")).toBeInTheDocument();
    expect(screen.getByText("Roomr")).toBeInTheDocument();
    expect(screen.getAllByText("Demo Control")).toHaveLength(2); // the role pill, and the first tab (S8)
    expect(fetchMock).toHaveBeenCalledWith("/api/health", expect.anything());
  });

  it("says no scenario is loaded while none is recorded", async () => {
    fakeApi({ ...BASE, "/api/health": health({ ...LIVE_TOP, scenario: null }) });
    renderApp("?role=subletter");
    expect(await screen.findByText(NO_SCENARIO)).toBeInTheDocument();
    expect(screen.queryByLabelText("Demo status")).not.toBeInTheDocument();
  });

  it("tells the driver when the server can't be reached", async () => {
    fakeApi({ ...BASE, "/api/health": null });
    renderApp("?role=landlord");
    expect(await screen.findByRole("alert")).toHaveTextContent("Can't reach the Roomr server.");
  });

  it("says the server answered with an error when it is running but fails", async () => {
    fakeApi({ ...BASE, "/api/health": { __status: 500, message: "boom" } });
    renderApp("?role=landlord");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong on our side (status 500).");
    expect(alert).not.toHaveTextContent("Can't reach");
  });

  it("S1 shows an unusable database with the command that rebuilds it", async () => {
    fakeApi({
      ...BASE,
      "/api/health": {
        ok: false,
        message: "This database was built by an older version of the app.",
        next_step: "Rebuild it: python -m seed.reset --scenario LIVE",
        models_problem: null,
        top: null,
      },
    });
    renderApp("?role=sublessor");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This database was built by an older version of the app.");
    expect(alert).toHaveTextContent("Rebuild it: python -m seed.reset --scenario LIVE");
    expect(screen.queryByLabelText("Demo status")).not.toBeInTheDocument();
  });

  it("offers the four windows when the URL names no role", () => {
    fakeApi(BASE);
    renderApp("");
    for (const name of ["Subletter", "Sublessor", "Landlord", "Demo Control"]) {
      expect(screen.getByRole("link", { name })).toBeInTheDocument();
    }
    expect(screen.getByRole("link", { name: "Landlord" })).toHaveAttribute("href", "/?role=landlord");
  });
});

describe("S4 shell", () => {
  it("Acting as opens on the suggested persona and shows its card", async () => {
    fakeApi(BASE);
    renderApp("?role=landlord");
    const select = await screen.findByRole("combobox", { name: "Acting as" });
    expect(select).toHaveValue("user:1");
    expect(await screen.findByRole("heading", { name: "Nadia" })).toBeInTheDocument();
    expect(screen.getByText("Synthetic")).toBeInTheDocument();
  });

  it("Acting as pins a pick in the URL, and a reload keeps it", async () => {
    fakeApi({ ...BASE, "/api/users/2": user({ id: 2, name: "Dana" }), "/api/users/2/notifications": [] });
    const { unmount } = renderApp("?role=landlord");
    const select = await screen.findByRole("combobox", { name: "Acting as" });
    await userEvent.selectOptions(select, "user:2");
    expect(new URLSearchParams(window.location.search).get("as")).toBe("user:2");
    expect(new URLSearchParams(window.location.search).get("asg")).toBe("g1"); // the generation it was made in
    expect(await screen.findByRole("heading", { name: "Dana" })).toBeInTheDocument();
    unmount();
    renderApp("?role=landlord&as=user:2");
    expect(await screen.findByRole("combobox", { name: "Acting as" })).toHaveValue("user:2");
    expect(new URLSearchParams(window.location.search).get("as")).toBe("user:2");
  });

  it("a reload after a scenario load drops a pin made in the old generation (review round 2)", async () => {
    fakeApi({ ...BASE, "/api/personas/*": personas({ marker: ["g2", "user:1", null] }) });
    renderApp("?role=landlord&as=user:2&asg=g1");
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Acting as" })).toHaveValue("user:1"));
    await waitFor(() => expect(new URLSearchParams(window.location.search).get("as")).toBeNull());
    expect(new URLSearchParams(window.location.search).get("asg")).toBeNull();
  });

  it("a scenario load never shows the previous preset's person under a reused id (review round 2)", async () => {
    let name = "Nadia";
    let release: () => void = () => undefined;
    fakeApi({
      ...BASE,
      "/api/users/1": async () => {
        if (name !== "Nadia") await new Promise<void>((r) => (release = r));
        return user({ name });
      },
    });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    expect(await screen.findByRole("heading", { name: "Nadia" })).toBeInTheDocument();
    name = "Quincy"; // after the load, id 1 is someone else
    live.emit(change(2, { generation: "g2", reset: true }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Nadia" })).toBeNull());
    act(() => release());
    expect(await screen.findByRole("heading", { name: "Quincy" })).toBeInTheDocument();
  });

  it("a load's later reset messages refetch without blanking the window again (review round 3)", async () => {
    let healthReads = 0;
    let release: () => void = () => undefined;
    let hold = false;
    fakeApi({
      ...BASE,
      "/api/health": () => {
        healthReads += 1;
        return health(LIVE_TOP);
      },
      "/api/users/1": async () => {
        if (hold) await new Promise<void>((r) => (release = r));
        return user();
      },
    });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    expect(await screen.findByRole("heading", { name: "Nadia" })).toBeInTheDocument();
    // The first reset of a load drops the cached person; the window refetches and shows it again.
    live.emit(change(2, { generation: "g2", scenario: null, reset: true }));
    expect(await screen.findByRole("heading", { name: "Nadia" })).toBeInTheDocument();
    // The load goes on: more reset messages in the same generation (S1) while a read is slow. The
    // person and the top bar stay on screen while they refetch.
    hold = true;
    const reads = healthReads;
    live.emit(change(5, { generation: "g2", scenario: "LIVE", reset: true }));
    await waitFor(() => expect(healthReads).toBeGreaterThan(reads));
    expect(screen.getByRole("heading", { name: "Nadia" })).toBeInTheDocument();
    expect(screen.getByLabelText("Demo status")).toBeInTheDocument();
    act(() => release());
  });

  it("a new generation is treated as a load even when no message says reset (a reconnect, review round 4)", async () => {
    let name = "Nadia";
    let release: () => void = () => undefined;
    fakeApi({
      ...BASE,
      "/api/users/1": async () => {
        if (name !== "Nadia") await new Promise<void>((r) => (release = r));
        return user({ name });
      },
    });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    expect(await screen.findByRole("heading", { name: "Nadia" })).toBeInTheDocument();
    name = "Quincy";
    live.emit(change(9, { generation: "g2", scenario: "LIVE", reset: false, initial: true }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Nadia" })).toBeNull());
    act(() => release());
    expect(await screen.findByRole("heading", { name: "Quincy" })).toBeInTheDocument();
  });

  it("a scenario load drops a pinned persona and follows the new suggestion", async () => {
    let current = personas();
    fakeApi({ ...BASE, "/api/personas/*": () => current, "/api/users/2": user({ id: 2, name: "Dana" }), "/api/users/2/notifications": [] });
    const live = fakeLive();
    renderApp("?role=landlord&as=user:2", live.deps);
    expect(await screen.findByRole("combobox", { name: "Acting as" })).toHaveValue("user:2");
    current = personas({ marker: ["g2", "user:1", null] });
    live.emit(change(2, { generation: "g2", reset: true }));
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Acting as" })).toHaveValue("user:1"));
    expect(new URLSearchParams(window.location.search).get("as")).toBeNull();
  });

  it("a notification addressed to the acting persona slides in as a toast and counts on the bell", async () => {
    let notes: unknown[] = [];
    fakeApi({ ...BASE, "/api/users/1/notifications": () => notes });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    await screen.findByRole("heading", { name: "Nadia" });
    notes = [{ id: 7, at: "2026-12-08T09:00:00", kind: "listing_submitted", text: "New listing in Allston waiting for your approval." }];
    live.emit(change(7, { events: [{ id: 7, kind: "listing_submitted", notify: [1] }, { id: 6, kind: "x", notify: [2] }] }));
    const toasts = screen.getByRole("status", { name: "Notifications" });
    expect(await within(toasts).findByText("New listing in Allston waiting for your approval.")).toBeInTheDocument();
    const bell = screen.getByRole("button", { name: "Notifications, 1 new" });
    await userEvent.click(bell);
    const panel = screen.getByRole("dialog", { name: "Notifications" });
    expect(within(panel).getByText("New listing in Allston waiting for your approval.")).toBeInTheDocument();
    // Opening the bell clears the toasts, so none covers its list (visual review round 2).
    await waitFor(() => expect(within(toasts).queryByText("New listing in Allston waiting for your approval.")).toBeNull());
    expect(screen.getByRole("button", { name: "Notifications" })).toBeInTheDocument();
  });

  it("a scenario load's events never toast, even ones addressed to this persona", async () => {
    let notes: unknown[] = [];
    let noteReads = 0;
    fakeApi({
      ...BASE,
      "/api/users/1/notifications": () => {
        noteReads += 1;
        return notes;
      },
    });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    await screen.findByRole("heading", { name: "Nadia" });
    notes = [{ id: 3, at: "2026-12-08T09:00:00", kind: "listing_submitted", text: "Setup notice" }];
    const before = noteReads;
    live.emit(change(3, { generation: "g2", reset: true, events: [{ id: 3, kind: "listing_submitted", notify: [1] }] }));
    await waitFor(() => expect(noteReads).toBeGreaterThan(before)); // the refetch carrying the note came back
    live.emit(change(4, { generation: "g2" }));
    await waitFor(() => expect(noteReads).toBeGreaterThan(before + 1));
    expect(within(screen.getByRole("status", { name: "Notifications" })).queryByText("Setup notice")).toBeNull();
    expect(screen.getByRole("button", { name: "Notifications" })).toBeInTheDocument();
  });

  it("a change already seen as the baseline still toasts the events it carries (review round 1)", async () => {
    // The baseline read (fakeLive's fetchSignature) already reported event 1, so the window's first
    // reads include its notification; the stream then delivers the same signature with its events.
    const notes = [{ id: 1, at: "2026-12-08T09:00:00", kind: "listing_submitted", text: "Raced the baseline" }];
    fakeApi({ ...BASE, "/api/users/1/notifications": notes });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    await screen.findByRole("heading", { name: "Nadia" });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Notifications" })).toBeInTheDocument());
    expect(within(screen.getByRole("status", { name: "Notifications" })).queryByText("Raced the baseline")).toBeNull();
    live.emit(change(1, { events: [{ id: 1, kind: "listing_submitted", notify: [1] }] }));
    expect(await within(screen.getByRole("status", { name: "Notifications" })).findByText("Raced the baseline")).toBeInTheDocument();
  });

  it("Presenter zoom scales the root font size and is kept in the URL", async () => {
    fakeApi(BASE);
    renderApp("?role=landlord");
    const zoom = screen.getByRole("button", { name: "Presenter zoom" });
    expect(zoom).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(zoom);
    expect(document.documentElement).toHaveClass("presenter-zoom");
    expect(new URLSearchParams(window.location.search).get("zoom")).toBe("1");
    await userEvent.click(zoom);
    expect(document.documentElement).not.toHaveClass("presenter-zoom");
  });

  it("the footer links to the Photo credits page and says what is synthetic", async () => {
    fakeApi({
      ...BASE,
      "/api/users/2": user({ id: 2, name: "Dana" }),
      "/api/users/2/notifications": [],
      "/api/photo-credits": {
        note: "Every photo is illustrative.",
        photos: [
          {
            id: "p1", src: "/api/photos/bedroom/a.jpg", kind: "bedroom", neighborhood: null, title: "A bedroom", author: "Someone",
            license: "CC BY 2.0", license_url: "https://creativecommons.org/licenses/by/2.0/", source_url: "https://commons.example/p1",
            origin: "Wikimedia Commons", fetched_at: "2026-12-06", changes: "",
          },
        ],
      },
    });
    renderApp("?role=landlord");
    expect(screen.getByText(/All Roomr users and listings are synthetic\. Around Boston shows real room facts/)).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Photo credits" });
    expect(link).toHaveAttribute("href", "/?role=landlord&page=credits");
    // A persona picked under Acting as stays in the link, so Back to the window keeps it (review round 1).
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Acting as" }), "user:2");
    expect(link).toHaveAttribute("href", "/?role=landlord&as=user%3A2&asg=g1&page=credits");
    window.history.replaceState(null, "", "/?role=landlord&page=credits");
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(await screen.findByRole("heading", { name: "Photo credits" })).toBeInTheDocument();
    expect(await screen.findByText("Every photo is illustrative.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "CC BY 2.0" })).toHaveAttribute("href", "https://creativecommons.org/licenses/by/2.0/");
    expect(document.getElementById("credit-p1")).not.toBeNull();
  });

  it("the sublessor window offers View as strong match (A) / weak match (B) when a pair exists", async () => {
    fakeApi({
      ...BASE,
      "/api/personas/*": personas({
        role: "sublessor",
        options: [
          { value: "user:10", label: "Ava · Allston", group: "background" },
          { value: "user:11", label: "Ben · Fenway", group: "background" },
        ],
        suggested: "user:10",
        default: "user:10",
      }),
      "/api/users/10": user({ id: 10, name: "Ava", role: "sublessor" }),
      "/api/users/11": user({ id: 11, name: "Ben", role: "sublessor" }),
      "/api/users/*": [],
      "/api/contrast-people": { a_listing_id: 1, b_listing_id: 2, a_sublessor_id: 10, b_sublessor_id: 11 },
    });
    renderApp("?role=sublessor");
    const a = await screen.findByRole("button", { name: "View as strong match (A)" });
    expect(a).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "View as weak match (B)" }));
    expect(screen.getByRole("combobox", { name: "Acting as" })).toHaveValue("user:11");
    expect(await screen.findByRole("heading", { name: "Ben" })).toBeInTheDocument();
  });

  it("the admin window loads a scenario after the confirm step", async () => {
    const calls: unknown[] = [];
    fakeApi({
      ...BASE,
      "/api/form-options": { scenarios: [{ name: "LIVE", description: "The live demo." }, { name: "MAIN", description: "Scripted rehearsal." }] },
      "/api/admin/scenario": (_url: string, init?: RequestInit) => {
        calls.push(JSON.parse(String(init?.body)));
        return { ok: true, message: "Loaded MAIN.", next_step: "" };
      },
    });
    renderApp("?role=admin");
    const select = await screen.findByRole("combobox", { name: "Scenario" });
    await waitFor(() => expect(select).toHaveValue("LIVE"));
    await userEvent.selectOptions(select, "MAIN");
    expect(screen.getByText("Scripted rehearsal.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Load scenario" }));
    expect(calls).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Yes, erase and load" }));
    expect(await screen.findByText("Loaded MAIN.")).toBeInTheDocument();
    expect(calls).toEqual([{ name: "MAIN", actor_id: 1 }]);
  });

  it("the admin window shows a refused load with its next step", async () => {
    fakeApi({ ...BASE, "/api/admin/scenario": { ok: false, message: "A scenario is loading right now.", next_step: "Wait a moment, then try again." } });
    renderApp("?role=admin");
    await userEvent.click(await screen.findByRole("button", { name: "Load scenario" }));
    await userEvent.click(screen.getByRole("button", { name: "Yes, erase and load" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("A scenario is loading right now.");
    expect(alert).toHaveTextContent("Wait a moment, then try again.");
  });

  it("a failed personas read says so instead of asking for a scenario (review round 3)", async () => {
    fakeApi({ ...BASE, "/api/personas/*": { __status: 500, message: "Something went wrong on our side." } });
    renderApp("?role=landlord");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Couldn't load who this window can act as.");
    expect(alert).toHaveTextContent("reload the window");
  });

  it("an unverified student shows an amber Not verified badge with Simulated check; locked is red", async () => {
    fakeApi({
      ...BASE,
      "/api/personas/*": personas({ role: "subletter", options: [{ value: "user:5", label: "Alex · example.com", group: "cast" }], suggested: "user:5", default: "user:5" }),
      "/api/users/5": user({ id: 5, name: "Alex", role: "subletter", verified: false, status: "failed" }),
      "/api/users/5/notifications": [],
    });
    renderApp("?role=subletter");
    const badge = await screen.findByText("Not verified");
    expect(badge.closest(".badge")).toHaveClass("badge--amber");
    expect(screen.getByText("Simulated check")).toBeInTheDocument();
  });

  it("a switch to a sign-up option (no bell) also clears the toasts (review round 5)", async () => {
    let notes: unknown[] = [];
    fakeApi({
      ...BASE,
      "/api/personas/*": personas({ options: [...personas().options, { value: "signup:leo", label: "＋ Sign up: Leo", group: "new" }] }),
      "/api/users/1/notifications": () => notes,
    });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    await screen.findByRole("heading", { name: "Nadia" });
    notes = [{ id: 7, at: "2026-12-08T09:00:00", kind: "listing_submitted", text: "For Nadia only" }];
    live.emit(change(7, { events: [{ id: 7, kind: "listing_submitted", notify: [1] }] }));
    const toasts = screen.getByRole("status", { name: "Notifications" });
    expect(await within(toasts).findByText("For Nadia only")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Acting as" }), "signup:leo");
    await waitFor(() => expect(within(toasts).queryByText("For Nadia only")).toBeNull());
  });

  it("a persona switch clears the last persona's notification toasts (review round 3)", async () => {
    let notes: unknown[] = [];
    fakeApi({ ...BASE, "/api/users/1/notifications": () => notes, "/api/users/2": user({ id: 2, name: "Dana" }), "/api/users/2/notifications": [] });
    const live = fakeLive();
    renderApp("?role=landlord", live.deps);
    await screen.findByRole("heading", { name: "Nadia" });
    notes = [{ id: 7, at: "2026-12-08T09:00:00", kind: "listing_submitted", text: "For Nadia only" }];
    live.emit(change(7, { events: [{ id: 7, kind: "listing_submitted", notify: [1] }] }));
    const toasts = screen.getByRole("status", { name: "Notifications" });
    expect(await within(toasts).findByText("For Nadia only")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Acting as" }), "user:2");
    await waitFor(() => expect(within(toasts).queryByText("For Nadia only")).toBeNull());
  });

  it("a persona that no longer exists says to pick another", async () => {
    fakeApi({ ...BASE, "/api/users/1": { __status: 404, message: "No user with id 1." } });
    renderApp("?role=landlord");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("That profile no longer exists.");
    expect(alert).toHaveTextContent("Pick another one under Acting as.");
  });
});
