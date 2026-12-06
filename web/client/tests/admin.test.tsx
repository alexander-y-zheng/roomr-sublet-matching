import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig } from "framer-motion";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DealOption, MarketCoverage, ModelCard, RankRow, StaffItem } from "../src/api/client";
import { ToastProvider } from "../src/design/Toast";
import { DashboardTab, MarketCoverageCard } from "../src/windows/Admin/Dashboard";
import { DemoClock, jumpBlock } from "../src/windows/Admin/DemoClock";
import { LiveControls, moveText, PICKED_TEXT, RankingTable } from "../src/windows/Admin/LiveControls";
import { curveRows, ModelCardTab, shareTicks } from "../src/windows/Admin/ModelCard";
import { StaffReview } from "../src/windows/Admin/StaffReview";
import { AddListing, modeName, Switches } from "../src/windows/Admin/Switches";
import { fakeApi } from "./fakeApi";

// S8 (web/CLAUDE.md 6.5): the admin window's controls, unit by unit, against a fake API.

afterEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

function wrap(ui: ReactNode, reduced: "always" | "never" = "always") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion={reduced}>
        <ToastProvider>{ui}</ToastProvider>
      </MotionConfig>
    </QueryClientProvider>,
  );
}

const ok = (message: string, next_step = "") => ({ ok: true, message, next_step, data: {} });
const refused = (message: string, next_step: string) => ({ ok: false, message, next_step, data: {} });
const toasts = () => screen.getByRole("status", { name: "Notifications" });
const WAIT = ["Move-in isn't confirmed for this deal yet.", "Confirm move-in in the subletter window first."];
const OPTIONS = {
  landlord_reminder_hours: 48,
  landlord_timeout_hours: 72,
  move_out_before_move_in: WAIT,
  model_modes: [
    { value: "hybrid", label: "Ranked by: hybrid model" },
    { value: "content", label: "Ranked by: content model" },
    { value: "rules", label: "Ranked by: rules (model unavailable)" },
  ],
};

function row(listing_id: number, neighborhood: string, rank: number, other_rank: number, match_pct = 60): RankRow {
  return { listing_id, neighborhood, rank, other_rank, match_pct };
}

describe("S8 live controls (L6, L7)", () => {
  it("moveText says where a room was at 0 swipes", () => {
    expect(moveText(row(1, "Fenway", 1, 10))).toBe("▲ was #10");
    expect(moveText(row(1, "Fenway", 4, 2))).toBe("▼ was #2");
    expect(moveText(row(1, "Fenway", 3, 3))).toBe("same place");
  });

  it("L6 the ranking table shows both columns for the same rooms, each move, the A/B tags and the left-out caption", () => {
    const ranking = {
      before: [row(178, "Somerville", 1, 2, 62), row(146, "West Medford", 2, 1, 59)],
      now: [row(146, "West Medford", 1, 2, 59), row(178, "Somerville", 2, 1, 57), row(154, "Mission Hill", 3, 10, 56)],
      left_out: 8,
    };
    wrap(<RankingTable ranking={ranking} swipes={8} tags={new Map([[154, "A"]])} />);
    const before = screen.getByRole("list", { name: "At 0 swipes" });
    const now = screen.getByRole("list", { name: "Now, after 8 swipes" });
    expect(within(before).getAllByRole("listitem").map((li) => li.getAttribute("aria-label"))).toEqual([
      "#1 Somerville, 62% match",
      "#2 West Medford, 59% match",
    ]);
    expect(within(now).getByRole("listitem", { name: "#1 West Medford, 59% match, ▲ was #2" })).toBeInTheDocument();
    expect(within(now).getByRole("listitem", { name: "#3 Mission Hill (A), 56% match, ▲ was #10" })).toBeInTheDocument();
    expect(within(now).getByText("▼ was #1")).toBeInTheDocument();
    expect(screen.getByText("Both columns rank the rooms still in the deck. 8 rooms already swiped are left out.")).toBeInTheDocument();
  });

  it("L6 one swipe and one room left out read in the singular", () => {
    wrap(<RankingTable ranking={{ before: [], now: [], left_out: 1 }} swipes={1} tags={new Map()} />);
    expect(screen.getByRole("heading", { name: "Now, after 1 swipe" })).toBeInTheDocument();
    expect(screen.getAllByText("No rooms left in the deck.")).toHaveLength(2);
    expect(screen.getByText(/1 room already swiped is left out\./)).toBeInTheDocument();
  });

  it("with no audience profile both buttons are off and the window says how to make one", async () => {
    // The API answers JSON null before an audience profile exists.
    vi.spyOn(globalThis, "fetch").mockImplementation(async () => new Response("null", { status: 200, headers: { "Content-Type": "application/json" } }));
    wrap(<LiveControls actor={5} contrast={null} />);
    expect(await screen.findByText(/^No audience profile yet: create one in the subletter window/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Pick contrast pair" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Show ranking before/after swipes" })).toBeDisabled();
  });

  it("L7 Pick contrast pair acts as staff, toasts that the windows move to A's people, and shows the pair", async () => {
    const calls: unknown[] = [];
    let picked = false;
    fakeApi({
      "/api/admin/audience": { user_id: 290, name: "Quinn", n_swipes: 8, ready: true },
      "/api/admin/contrast": () =>
        picked
          ? {
              summary: "A: Ashley, 75% · B: Frank, 21%",
              warning: null,
              gap_points: 54,
              a_room: "Davis Square · $950/month",
              b_room: "Salem · $975/month",
              b_rank: 21,
              b_of: 23,
              a_landlord: "Harbor Gate Rentals",
            }
          : null,
      "/api/admin/contrast-pair": (_u: string, init?: RequestInit) => {
        calls.push(JSON.parse(String(init?.body)));
        picked = true;
        return ok("Saved the contrast pair.");
      },
    });
    wrap(<LiveControls actor={5} contrast={null} />);
    expect(await screen.findByText("Audience profile: Quinn · 8 swipes")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Pick contrast pair" }));
    expect(await within(toasts()).findByText(PICKED_TEXT)).toBeInTheDocument();
    expect(calls).toEqual([{ subletter_id: 290, actor_id: 5 }]);
    const pair = await screen.findByRole("group", { name: "Contrast pair" });
    expect(within(pair).getByText("A: Ashley, 75% · B: Frank, 21%")).toBeInTheDocument();
    expect(within(pair).getByText(/gap 54 points/)).toBeInTheDocument();
    expect(within(pair).getByText(/B's household ranks the profile #21 of 23\./)).toBeInTheDocument();
    expect(within(pair).getByText(/\(Harbor Gate Rentals\)/)).toBeInTheDocument();
  });

  it("a small gap shows the warning; a refused pick shows the refusal with its next step", async () => {
    fakeApi({
      "/api/admin/audience": { user_id: 290, name: "Quinn", n_swipes: 0, ready: true },
      "/api/admin/contrast": {
        summary: "A: Ashley, 60% · B: Frank, 40%",
        warning: "No pair reaches a 30-point gap; showing the widest (20 points).",
        gap_points: 20,
        a_room: "x",
        b_room: "y",
        b_rank: null,
        b_of: null,
        a_landlord: null,
      },
      "/api/admin/contrast-pair": refused("No eligible rooms for this profile.", "Widen the budget, then pick again."),
    });
    wrap(<LiveControls actor={null} contrast={null} />);
    expect(await screen.findByText("No pair reaches a 30-point gap; showing the widest (20 points).")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Pick contrast pair" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No eligible rooms for this profile.");
    expect(alert).toHaveTextContent("Widen the budget, then pick again.");
  });

  it("Show ranking reads the audience's ranking and toggles to Hide", async () => {
    const ranking = { before: [row(1, "Fenway", 1, 1)], now: [row(1, "Fenway", 1, 1)], left_out: 0 };
    const fetchMock = fakeApi({
      "/api/admin/audience": { user_id: 290, name: "Quinn", n_swipes: 0, ready: true },
      "/api/admin/contrast": () => null,
      "/api/admin/ranking?user_id=290": ranking,
    });
    wrap(<LiveControls actor={5} contrast={{ a_listing_id: 1, b_listing_id: 2 }} />);
    await userEvent.click(await screen.findByRole("button", { name: "Show ranking before/after swipes" }));
    expect(await screen.findByRole("listitem", { name: "#1 Fenway (A), 60% match, same place" })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith("/api/admin/ranking?user_id=290", expect.anything());
    await userEvent.click(screen.getByRole("button", { name: "Hide ranking before/after swipes" }));
    expect(screen.queryByRole("group", { name: "Ranking before and after swipes" })).not.toBeInTheDocument();
  });
});

function deal(over: Partial<DealOption> = {}): DealOption {
  return {
    match_id: 7,
    label: "Leo in Maya's room (Mission Hill) · Paid, money held",
    move_in: "2027-01-02T09:00:00",
    move_out: "2027-06-30T09:00:00",
    moved_in: false,
    ...over,
  };
}

describe("S8 demo clock (M1 jumps, F3)", () => {
  it("jumpBlock: move-out waits for move-in; a time already past is off", () => {
    const now = "2026-12-08T09:00:00";
    expect(jumpBlock(deal(), "move_in", now, WAIT)).toBeNull();
    expect(jumpBlock(deal(), "move_out", now, WAIT)).toBe(WAIT.join(" "));
    expect(jumpBlock(deal({ moved_in: true }), "move_out", now, WAIT)).toBeNull();
    expect(jumpBlock(deal(), "move_in", "2027-01-02T09:00:00", WAIT)).toBe("The clock is at this time now.");
    expect(jumpBlock(deal(), "move_in", "2027-01-03T09:00:00", WAIT)).toMatch(/^Already past \(/);
    expect(jumpBlock(null, "move_in", now, WAIT)).toBeNull();
  });

  it("shows the time, +1 day and +72 hours act as staff; with no deal the jumps are off and say why", async () => {
    const calls: unknown[] = [];
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/admin/clock-deals": [],
      "/api/admin/clock/advance": (_u: string, init?: RequestInit) => {
        calls.push(JSON.parse(String(init?.body)));
        return ok("Clock moved 72 h.");
      },
    });
    wrap(<DemoClock actor={5} now="2026-12-08T09:00:00" />);
    expect(screen.getByText("Tue, Dec 8, 9:00 AM")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Jump to move-in" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Jump to move-out" })).toBeDisabled();
    expect(await screen.findByText(/Jump to move-in and move-out need a deal with an agreement/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "+72 hours" }));
    await userEvent.click(screen.getByRole("button", { name: "+1 day" }));
    await waitFor(() => expect(calls).toEqual([{ days: 0, hours: 72, actor_id: 5 }, { days: 1, hours: 0, actor_id: 5 }]));
    expect(await within(toasts()).findAllByText("Clock moved 72 h.")).not.toHaveLength(0);
  });

  it("the Deal select picks the deal; move-out is off with the reason until move-in; Jump to move-in sends that deal", async () => {
    const calls: unknown[] = [];
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/admin/clock-deals": [deal(), deal({ match_id: 9, label: "Jordan in Noor's room (Brighton) · Moved in", moved_in: true, move_in: "2027-01-05T09:00:00", move_out: "2027-06-20T09:00:00" })],
      "/api/admin/clock/jump": (_u: string, init?: RequestInit) => {
        calls.push(JSON.parse(String(init?.body)));
        return ok("Clock moved to move-in.");
      },
    });
    wrap(<DemoClock actor={5} now="2026-12-08T09:00:00" />);
    const select = await screen.findByRole("combobox", { name: "Deal" });
    expect(select).toHaveValue("7");
    const moveOut = screen.getByRole("button", { name: "Jump to move-out" });
    expect(moveOut).toBeDisabled();
    expect(moveOut).toHaveAccessibleDescription(WAIT.join(" "));
    await userEvent.click(screen.getByRole("button", { name: "Jump to move-in" }));
    await waitFor(() => expect(calls).toEqual([{ match_id: 7, to: "move_in", actor_id: 5 }]));
    await userEvent.selectOptions(select, "9");
    expect(screen.getByRole("button", { name: "Jump to move-out" })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Jump to move-out" }));
    await waitFor(() => expect(calls).toContainEqual({ match_id: 9, to: "move_out", actor_id: 5 }));
  });

  it("a refused jump shows the refusal with its next step", async () => {
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/admin/clock-deals": [deal()],
      "/api/admin/clock/jump": refused("That deal has finished.", "Pick another deal."),
    });
    wrap(<DemoClock actor={5} now="2026-12-08T09:00:00" />);
    await userEvent.click(await screen.findByRole("button", { name: "Jump to move-in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That deal has finished.Pick another deal.");
  });
});

describe("S8 switches and Add listing (F10, F11)", () => {
  it("modeName drops the deck prefix", () => {
    expect(modeName("Ranked by: rules (model unavailable)")).toBe("rules (model unavailable)");
  });

  it("F11 the ranking mode switches to rules as staff; the force-fail switch turns on", async () => {
    const calls: [string, unknown][] = [];
    let mode = "hybrid";
    let force = false;
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/admin/switches": () => ({ requested_mode: mode, force_fail: force }),
      "/api/admin/model-mode": (_u: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as { mode: string };
        calls.push(["mode", body]);
        mode = body.mode;
        return ok("Ranking mode: rules.");
      },
      "/api/admin/force-fail": (_u: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as { on: boolean };
        calls.push(["force", body]);
        force = body.on;
        return ok("The student check now fails for every email.");
      },
    });
    wrap(<Switches actor={5} modeLabel="Ranked by: hybrid model" />);
    const hybrid = await screen.findByRole("radio", { name: "hybrid model" });
    expect(hybrid).toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: "rules (model unavailable)" }));
    await waitFor(() => expect(screen.getByRole("radio", { name: "rules (model unavailable)" })).toBeChecked());
    const toggle = screen.getByRole("switch", { name: "Force the student check to fail" });
    expect(toggle).not.toBeChecked();
    await userEvent.click(toggle);
    await waitFor(() => expect(toggle).toBeChecked());
    expect(calls).toEqual([
      ["mode", { mode: "rules", actor_id: 5 }],
      ["force", { on: true, actor_id: 5 }],
    ]);
  });

  it("says when the models can't serve the requested mode", async () => {
    fakeApi({ "/api/form-options": OPTIONS, "/api/admin/switches": { requested_mode: "hybrid", force_fail: false } });
    wrap(<Switches actor={5} modeLabel="Ranked by: rules (model unavailable)" />);
    expect(await screen.findByText("Models unavailable for this mode: rules (model unavailable).")).toBeInTheDocument();
  });

  it("F10 Add listing names Elena's room, runs once, and then says it is already listed", async () => {
    let added = false;
    fakeApi({
      "/api/admin/add-listing": (_u: string, init?: RequestInit) => {
        if (init?.method === "POST") {
          added = true;
          return ok("Elena's room is live.");
        }
        return { added, sublessor_name: "Elena", landlord_company: "Harbor Gate Rentals", neighborhood: "West Medford", rent: 700, start_date: "2027-01-04", end_date: "2027-06-26" };
      },
    });
    wrap(<AddListing actor={5} />);
    const button = await screen.findByRole("button", { name: "Add listing" });
    expect(screen.getByText("Elena's West Medford room · $700 · Jan 4 to Jun 26, 2027")).toBeInTheDocument();
    expect(screen.getByText(/Harbor Gate Rentals approves it, so it goes live and every waitlisted subletter it fits gets an alert/)).toBeInTheDocument();
    await userEvent.click(button);
    expect(await within(toasts()).findByText("Elena's room is live.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "Add listing" })).toBeDisabled());
    expect(screen.getByText("Elena's room is already listed. Load a scenario to start over.")).toBeInTheDocument();
  });
});

function item(over: Partial<StaffItem> = {}): StaffItem {
  return {
    id: 1,
    kind: "listing_flag",
    kind_label: "Listing",
    status: "open",
    status_label: "Open",
    reasons: ["Price is 74% below the median for similar listings within 1 mile.", 'Asks for payment outside the platform ("Zelle").'],
    context: "Riley's listing in Back Bay · $650/month · under staff review",
    text: "Zelle the deposit to hold it",
    open: true,
    decided_by: "clear_fraud",
    ...over,
  };
}

describe("S8 staff review (F4, F5, R-TRUST-04)", () => {
  it("F4 an open flag shows its reasons, context and text with Clear / Confirm fraud; Confirm fraud posts as staff", async () => {
    const calls: [string, unknown][] = [];
    fakeApi({
      "/api/staff-items/*": (url: string, init?: RequestInit) => {
        calls.push([url, JSON.parse(String(init?.body))]);
        return ok("Fraud confirmed: the listing is removed.");
      },
    });
    wrap(<StaffReview items={[item()]} actor={5} />);
    expect(screen.getByRole("heading", { name: "Staff review (1 open)" })).toBeInTheDocument();
    const card = screen.getByRole("article", { name: "Listing · item 1" });
    expect(within(card).getAllByRole("listitem")).toHaveLength(2);
    expect(within(card).getByText(/74% below the median/)).toBeInTheDocument();
    expect(within(card).getByText(/"Zelle"/)).toBeInTheDocument();
    expect(within(card).getByText("“Zelle the deposit to hold it”")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Clear" })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Confirm fraud" }));
    expect(await within(toasts()).findByText("Fraud confirmed: the listing is removed.")).toBeInTheDocument();
    expect(calls).toEqual([["/api/staff-items/1/confirm-fraud", { actor_id: 5 }]]);
  });

  it("an ownership review takes Reject / Approve, never Clear / Confirm fraud", async () => {
    const calls: string[] = [];
    fakeApi({
      "/api/staff-items/*": (url: string) => {
        calls.push(url);
        return ok("Approved: Beacon Row Realty is verified.");
      },
    });
    wrap(
      <StaffReview
        items={[item({ id: 4, kind: "ownership_review", kind_label: "Ownership review", reasons: ["We couldn't find parcel RP-99999-001 in city records."], context: "Beacon Row Realty · deed", text: null, decided_by: "approve_reject" })]}
        actor={5}
      />,
    );
    const card = screen.getByRole("article", { name: "Ownership review · item 4" });
    expect(within(card).queryByRole("button", { name: "Clear" })).not.toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Confirm fraud" })).not.toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Reject" })).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(calls).toEqual(["/api/staff-items/4/approve-ownership"]));
  });

  it("a refused decision shows its next step; resolved items fold away; nothing open says so", async () => {
    fakeApi({ "/api/staff-items/*": refused("This item was already decided.", "Reload the queue.") });
    const { rerender } = wrap(<StaffReview items={[item({ id: 2, kind_label: "Chat message" }), item({ id: 3, open: false, status: "fraud_confirmed", status_label: "Fraud confirmed" })]} actor={5} />);
    await userEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This item was already decided.Reload the queue.");
    expect(screen.getByText("Resolved (1)")).toBeInTheDocument();
    rerender(
      <QueryClientProvider client={new QueryClient()}>
        <StaffReview items={[]} actor={5} />
      </QueryClientProvider>,
    );
    expect(screen.getByText("Nothing to review")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Staff review (0 open)" })).toBeInTheDocument();
  });
});

const ROWS = (labels: string[]) => labels.map((label, i) => ({ label, unit: "students", setup: i, run: 1, total: i + 1 }));
const DASH = {
  scenario: "LIVE",
  funnel: ROWS(["Signed up", "Verified (school email)", "Listing live", "Swiped", "Matched", "Proposed", "Landlord approved", "Signed"]),
  dropoffs: ROWS(["Failed school-email checks", "One-sided likes (no match yet)"]),
  market: [{ label: "Invites sent to posters outside Roomr", unit: "invites", setup: 0, run: 2, total: 2 }],
  filled_before_move_out: 1,
  signed_listings: 1,
  live_listings: 208,
  median_days_to_signed: 3.5,
  setup_events: 35,
  run_events: 12,
};

const COVERAGE: MarketCoverage = {
  snapshot_date: "2026-12-01",
  total_rows: 983,
  rows_by_origin: { craigslist: 330, portals: 191, internet_archive: 462 },
  active_rows: 520,
  active_usable_rows: 448,
  active_priced_rows: 425,
  portal_cross_posts: 17,
  reposts_merged: 6,
  duplicates_merged: 23,
  active_entries: 419,
  on_roomr: 197,
  around_boston: 222,
  price_flagged: 21,
  sources: [
    { key: "craigslist", name: "Craigslist Boston", short_name: "Craigslist", status: "live", rows: 330, active_rows: 330, last_crawl: "2026-12-01", note: "Two searches." },
    { key: "reddit", name: "Reddit (Boston-area housing communities)", short_name: "Reddit", status: "planned", rows: null, active_rows: null, last_crawl: null, note: "Through Reddit's official API." },
  ],
  planned_note: "Meta platforms don't allow scraping, so Facebook and Instagram would come from partnerships and from users pasting a link to their own post; Reddit through its official API.",
};

describe("S8 dashboard (L13, R-LOG-01) and Market coverage (R-AGG-01)", () => {
  it("L13 shows the metrics, the funnel chart, and the setup / this-run / total columns", async () => {
    fakeApi({ "/api/admin/dashboard": DASH, "/api/market/coverage": COVERAGE });
    wrap(<DashboardTab />);
    expect(await screen.findByText("1 of 208")).toBeInTheDocument();
    expect(screen.getByText("3.5")).toBeInTheDocument();
    expect(screen.getByText(/the preset's own setup \(35 events\) and this run \(12 events since the scenario loaded\)/)).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: "Funnel chart" })).toBeInTheDocument();
    const funnel = screen.getByRole("table", { name: "Funnel" });
    expect(within(funnel).getAllByRole("columnheader").map((h) => h.textContent)).toEqual(["Step", "Counted in", "Preset setup", "This run", "Total"]);
    expect(within(funnel).getAllByRole("row")).toHaveLength(9);
    const signed = within(funnel).getByRole("row", { name: /^Signed students/ });
    expect(within(signed).getAllByRole("cell").map((c) => c.textContent)).toEqual(["students", "7", "1", "8"]);
    expect(screen.getByRole("table", { name: "Drop-off reasons" })).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Market coverage" })).toBeInTheDocument();
  });

  it("the Market coverage card shows the scraped totals, merges, scams caught, invites and live vs planned sources", () => {
    wrap(<MarketCoverageCard coverage={COVERAGE} invites={DASH.market[0]} />);
    expect(screen.getByText("983")).toBeInTheDocument();
    expect(screen.getByText("Craigslist 330 · University portals 191 · Internet Archive 462")).toBeInTheDocument();
    expect(screen.getByText("23")).toBeInTheDocument();
    expect(screen.getByText("17 portal cross-posts and 6 Craigslist reposts")).toBeInTheDocument();
    expect(screen.getByText("Scams caught by the price check")).toBeInTheDocument();
    expect(screen.getByText("21")).toBeInTheDocument();
    expect(screen.getByText("197 on Roomr (the pool's scraped rooms, reposts merged) · 222 in Around Boston (unverified)")).toBeInTheDocument();
    expect(screen.getByText("2 this run · 0 in the preset's setup")).toBeInTheDocument();
    const sources = screen.getByRole("table", { name: "Sources" });
    expect(within(within(sources).getByRole("row", { name: /^Craigslist Boston/ })).getByText("Live")).toBeInTheDocument();
    const reddit = within(sources).getByRole("row", { name: /^Reddit/ });
    expect(within(reddit).getByText("Planned")).toBeInTheDocument();
    expect(within(reddit).getAllByText("—")).toHaveLength(3); // never a row count for a planned source
    expect(screen.getByText(COVERAGE.planned_note)).toBeInTheDocument();
  });
});

const CARD: ModelCard = {
  data_source: "synthetic",
  data_note: "All training data is synthetic.",
  rows: { subletters: 300, listings: 220, subletter_swipes: 8569, household_swipes: 3327, mutual_likes: 1352 },
  evaluation: { users: 58, cards: 847 },
  comparison: [
    { label: "Random order", roc_auc: 0.5, precision: 0.186295, precision_se: 0.018125 },
    { label: "LightGBM content", roc_auc: 0.824503, precision: 0.351724, precision_se: 0.033113 },
  ],
  curve: [0, 5].flatMap((k) =>
    [
      ["Random order", 0.347],
      ["Content model", 0.569],
      ["CF only", k ? 0.445 : 0.341],
      ["Hybrid", k ? 0.555 : 0.569],
    ].map(([method, mean]) => ({ k, method: String(method), mean: Number(mean), se: 0.04 })),
  ),
  curve_line: 'At 10 swipes the hybrid is within noise of the content model alone. Swipes add "Because you liked…" reasons.',
  top_factors: { "Model A: does the subletter like the room?": [{ label: "Commute minutes", importance: 0.29554 }] },
  limitations: ["Synthetic data: the metrics show the models recover the generator's preferences."],
  snapshot_sha256: "9859760420c2a705f113ad649d9184014180a9e67c69fdee580d9ffd1d6e3d08",
};

describe("S8 model card (L13, root 12.5)", () => {
  it("shareTicks gives round ticks for the factor charts", () => {
    expect(shareTicks(0.2955)).toEqual([0, 0.1, 0.2, 0.3]);
    expect(shareTicks(0.2066)).toEqual([0, 0.1, 0.2, 0.3]);
    expect(shareTicks(0.18)).toEqual([0, 0.05, 0.1, 0.15, 0.2]);
    expect(shareTicks(0)).toEqual([0, 0.05]);
  });

  it("curveRows puts each k in one row with every method", () => {
    expect(curveRows(CARD)).toEqual([
      { k: 0, "Random order": 0.347, "Content model": 0.569, "CF only": 0.341, Hybrid: 0.569 },
      { k: 5, "Random order": 0.347, "Content model": 0.569, "CF only": 0.445, Hybrid: 0.555 },
    ]);
  });

  it("L13 shows the data source, the comparison table, the curve, the curve line word for word, factors and data notes", async () => {
    fakeApi({ "/api/admin/model-card": CARD, "/api/admin/data-notes": { pool_rooms: 220, real_rooms: 200, synthetic_rooms: 20, dates_set: { "Jan 4 to Jun 26, 2027": 0, "Jul 6 to Dec 18, 2027": 66 } } });
    wrap(<ModelCardTab />);
    expect(await screen.findByText("Data source: synthetic")).toBeInTheDocument();
    expect(screen.getByText(/300/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Comparison table" });
    // Review round 1: the table counts mutual likes and the curve subletter likes; each says which.
    expect(within(table).getByRole("columnheader", { name: "Precision@5 (mutual likes)" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Learning curve: precision@5 of subletter likes after k swipes of history" })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /LightGBM content 0\.825 0\.352 ± 0\.033/ })).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: /^Learning curve chart/ })).toBeInTheDocument();
    expect(screen.getByTestId("curve-line").textContent).toBe(CARD.curve_line);
    const numbers = screen.getByRole("table", { name: "Curve numbers" });
    expect(within(numbers).getByRole("row", { name: /^CF only 0\.341 ± 0\.040 0\.445 ± 0\.040$/ })).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: "Top factors: Model A: does the subletter like the room?" })).toHaveTextContent("Commute minutes: 29.6% of split gain");
    expect(await screen.findByText(/20 synthetic rooms/)).toBeInTheDocument();
    expect(screen.getByText(/Jan 4 to Jun 26, 2027: 0; Jul 6 to Dec 18, 2027: 66/)).toBeInTheDocument();
    expect(screen.getByText("Synthetic data: the metrics show the models recover the generator's preferences.")).toBeInTheDocument();
  });

  it("a missing model card shows the server's message and next step", async () => {
    fakeApi({
      "/api/admin/model-card": { __status: 404, message: "The model card file is missing or unreadable.", next_step: "Run python -m ml.train from demo/." },
      "/api/admin/data-notes": { pool_rooms: 0, real_rooms: 0, synthetic_rooms: 0, dates_set: {} },
    });
    wrap(<ModelCardTab />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The model card file is missing or unreadable.");
    expect(alert).toHaveTextContent("Run python -m ml.train from demo/.");
  });
});
