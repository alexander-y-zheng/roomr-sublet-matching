import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig } from "framer-motion";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ExternalMatch, FormOptions, ListingCard, ListingDeck } from "../src/api/client";
import { ToastProvider } from "../src/design/Toast";
import { AroundBoston, INVITE_SENT } from "../src/features/market/AroundBoston";
import { holdBack, isHeldBack, releaseHoldBack, resetHoldBack } from "../src/features/notifications/holdBack";
import { MatchOverlay } from "../src/features/swipe/MatchOverlay";
import { SwipeDeck } from "../src/features/swipe/SwipeDeck";
import { SwipeButtons } from "../src/features/swipe/SwipeButtons";
import {
  COMMIT_PX,
  FLING_PX_PER_S,
  MAX_ROTATE_DEG,
  openingPhoto,
  rankMoves,
  rotationFor,
  stampOpacity,
  swipeDecision,
} from "../src/features/swipe/threshold";
import { formatDateRange, formatMoney, plural } from "../src/format";
import { AudienceForm } from "../src/windows/Subletter/AudienceForm";
import { NoMatch, WAITLISTED } from "../src/windows/Subletter/NoMatch";
import { failedCheckText } from "../src/windows/VerifyPanel";
import { fakeApi } from "./fakeApi";

vi.mock("canvas-confetti", () => ({ default: vi.fn() }));

afterEach(() => {
  window.history.replaceState(null, "", "/");
  resetHoldBack();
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

const CHAIN = {
  caption: "Simulated checks.",
  passed: true,
  steps: [
    { key: "owner" as const, label: "Owner verified (deed + city record)", status: "pass" as const, detail: "" },
    { key: "tenant" as const, label: "Tenant confirmed by owner", status: "pass" as const, detail: "" },
  ],
};

function room(id: number, over: Partial<ListingCard> = {}): ListingCard {
  return {
    listing_id: id,
    neighborhood: `Place ${id}`,
    rent: 1000 + id,
    start_date: "2027-01-04",
    end_date: "2027-06-26",
    dates_adjusted: false,
    room_type: "private_room",
    beds: 2,
    baths: 1,
    facts: ["Furnished", "In-unit laundry"],
    generated_description: "Private room in a 2-bedroom apartment.",
    listing_text: null,
    roommate_names: ["Sam"],
    household: { Bedtime: "11 to 1" },
    sublessor_id: 100 + id,
    sublessor_name: `Host${id}`,
    sublessor_school: "Northeastern University",
    sublessor_verified: true,
    badge: "Synthetic · real room facts",
    match_score: 0.8,
    match_pct: 90 - id,
    reasons: [
      { feature: "commute_min", text: "20 min to Kendall Square", value: 20 },
      { feature: "bedtime_match", text: "Same bedtime", value: "11_to_1" },
    ],
    watchouts: [{ feature: "price_ratio", text: "Near the top of your budget", value: 0.95 }],
    warning: null,
    commute_label: "20 min to Kendall Square (estimate)",
    top_pick: false,
    scores: {},
    reasons_text: "",
    trust: CHAIN,
    photo_start: 0,
    photos: [
      { src: `/api/photos/bedroom/${id}.jpg`, kind: "bedroom", label: "Illustrative photo · not this room", credit_id: `b${id}` },
      { src: `/api/photos/common/${id}.jpg`, kind: "common", label: "Illustrative photo · not this room", credit_id: `c${id}` },
    ],
    ...over,
  };
}

function deck(cards: ListingCard[], over: Partial<ListingDeck> = {}): ListingDeck {
  return {
    mode: "hybrid",
    mode_label: "Ranked by: hybrid model",
    n_swipes: 0,
    cf_weight: 0,
    top_pick_id: null,
    top_pick_is_new: false,
    empty_message: cards.length ? null : "No rooms match yet.",
    next_steps: cards.length ? [] : ["Widen your budget", "Pick a different work area or dates", "Join the waitlist"],
    failed_checks: {},
    cards,
    ...over,
  };
}

const REASONS = [
  { value: "too_far", label: "Too far" },
  { value: "too_expensive", label: "Too expensive" },
];

function renderDeck(onMatch = vi.fn(), noteDefault = "", paused = false) {
  return wrap(
    <SwipeDeck
      userId={7}
      reasons={REASONS}
      noteMax={140}
      noteDefault={noteDefault}
      onMatch={onMatch}
      paused={paused}
      empty={(d) => <p>EMPTY: {d.empty_message}</p>}
    />,
  );
}

const cardName = () => screen.getByTestId("swipe-card").getAttribute("aria-label");

describe("S5 swipe threshold logic (web 5.3)", () => {
  it("commits past 120 px or on a fling, and springs back otherwise", () => {
    expect(swipeDecision(COMMIT_PX, 0)).toBe("like");
    expect(swipeDecision(-COMMIT_PX - 1, 0)).toBe("pass");
    expect(swipeDecision(COMMIT_PX - 1, 0)).toBeNull();
    expect(swipeDecision(60, FLING_PX_PER_S)).toBe("like");
    expect(swipeDecision(-60, -FLING_PX_PER_S - 100)).toBe("pass");
    expect(swipeDecision(60, -FLING_PX_PER_S)).toBeNull(); // flung back toward the middle
    expect(swipeDecision(10, FLING_PX_PER_S * 2)).toBeNull(); // a twitch never swipes
  });

  it("tilts up to ±15° and fades the stamp in with the distance", () => {
    expect(rotationFor(0)).toBe(0);
    expect(rotationFor(10_000)).toBe(MAX_ROTATE_DEG);
    expect(rotationFor(-10_000)).toBe(-MAX_ROTATE_DEG);
    expect(stampOpacity(COMMIT_PX / 2, "like")).toBeCloseTo(0.5);
    expect(stampOpacity(COMMIT_PX * 2, "like")).toBe(1);
    expect(stampOpacity(COMMIT_PX, "pass")).toBe(0);
    expect(stampOpacity(-COMMIT_PX, "pass")).toBe(1);
  });

  it("L5 counts a room as moved only when the re-rank moved it, not because a swiped room left", () => {
    expect(rankMoves([1, 2, 3, 4], [2, 3, 4], new Set([1])).size).toBe(0);
    const moves = rankMoves([1, 2, 3, 4], [4, 2, 3], new Set([1]));
    expect(moves.get(4)).toBe(2);
    expect(moves.get(2)).toBe(-1);
    expect(moves.get(3)).toBe(-1);
  });

  it("S9 a room that arrives or leaves elsewhere shifts nobody: only re-ranked rooms move", () => {
    expect(rankMoves([1, 2, 3], [1, 9, 2, 3], new Set()).size).toBe(0); // 9 just went live
    expect(rankMoves([1, 2, 3, 4], [1, 3, 4], new Set()).size).toBe(0); // 2 went on hold elsewhere
    const moves = rankMoves([1, 2, 3], [9, 3, 1, 2], new Set());
    expect(moves.get(3)).toBe(2);
    expect(moves.get(1)).toBe(-1);
    expect(moves.get(2)).toBe(-1);
  });

  it("S11 opens on photo_start, or the next photo when the last card opened on the same one", () => {
    expect(openingPhoto(["a", "b"], 0, null)).toBe(0);
    expect(openingPhoto(["a", "b"], 1, null)).toBe(1);
    expect(openingPhoto(["a", "b"], 0, "a")).toBe(1);
    expect(openingPhoto(["a"], 0, "a")).toBe(0);
    expect(openingPhoto([], 0, "a")).toBe(0);
  });

  it("formats money, date ranges and counts", () => {
    expect(formatMoney(1300)).toBe("$1,300");
    expect(formatDateRange("2027-01-04", "2027-06-26")).toBe("Jan 4 to Jun 26, 2027");
    expect(formatDateRange("2026-12-23", "2027-07-01")).toBe("Dec 23, 2026 to Jul 1, 2027");
    expect(plural(1, "room")).toBe("1 room");
    expect(plural(2, "try", "tries")).toBe("2 tries");
    expect(failedCheckText(2)).toBe("Simulated check failed: use a school email. 2 tries left.");
    expect(failedCheckText(1)).toBe("Simulated check failed: use a school email. 1 try left.");
  });
});

describe("S5 swipe deck", () => {
  it("L4 shows the top card with match %, reasons, watch-outs, trust chain, Synthetic badge and the mode", async () => {
    fakeApi({ "/api/subletters/7/deck": deck([room(1, { top_pick: true }), room(2)]) });
    renderDeck();
    const card = await screen.findByTestId("swipe-card");
    expect(within(card).getByText("89%")).toBeInTheDocument();
    expect(within(card).getByText("Top pick today")).toBeInTheDocument();
    expect(within(card).getByText("Same bedtime").closest(".chip")).toHaveClass("chip--reason");
    expect(within(card).getByText("Near the top of your budget").closest(".chip")).toHaveClass("chip--watchout");
    expect(within(card).getByRole("button", { name: /Chain of trust/ })).toBeInTheDocument();
    expect(within(card).getByText("Synthetic · real room facts")).toBeInTheDocument();
    expect(screen.getByText("Ranked by: hybrid model")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Up next" })).getByText("Place 2")).toBeInTheDocument();
  });

  it("marks dates set for the demo and shows the partial-overlap warning", async () => {
    fakeApi({ "/api/subletters/7/deck": deck([room(1, { dates_adjusted: true, warning: "Partial date overlap: covers 80% of your dates" })]) });
    renderDeck();
    await screen.findByTestId("swipe-card");
    expect(screen.getByText("(dates set for the demo)")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("Partial date overlap");
  });

  it("♥ Like sends the detail and note, then shows the next card; a pass reason goes with a pass", async () => {
    let cards = [room(1), room(2), room(3)];
    const bodies: unknown[] = [];
    fakeApi({
      "/api/subletters/7/deck": () => deck(cards),
      "/api/subletters/7/swipes": (_: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as { listing_id: number };
        bodies.push(body);
        cards = cards.filter((c) => c.listing_id !== body.listing_id);
        return { ok: true, message: "Liked.", next_step: "", data: { matched: false } };
      },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "In-unit laundry" }));
    await userEvent.type(screen.getByRole("textbox", { name: /Note with your like/ }), "Love it");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(cardName()).toBe("Swipe card: Place 2"));
    expect(bodies[0]).toEqual({ listing_id: 1, liked: true, note: "Love it", target_detail: "In-unit laundry", pass_reason: null });
    // ✕ Pass opens the optional reasons; a reason passes with it.
    await userEvent.click(screen.getByRole("button", { name: "✕ Pass" }));
    await userEvent.click(screen.getByRole("button", { name: "Too far" }));
    await waitFor(() => expect(cardName()).toBe("Swipe card: Place 3"));
    expect(bodies[1]).toEqual({ listing_id: 2, liked: false, note: null, target_detail: null, pass_reason: "too_far" });
    // Pressing ✕ Pass again skips the reason.
    await userEvent.click(screen.getByRole("button", { name: "✕ Pass" }));
    await userEvent.click(screen.getByRole("button", { name: "✕ Pass" }));
    await waitFor(() => expect(bodies).toHaveLength(3));
    expect(bodies[2]).toMatchObject({ listing_id: 3, liked: false, pass_reason: null });
    expect(await screen.findByText("EMPTY: No rooms match yet.")).toBeInTheDocument();
  });

  it("the → and ← keys swipe, but not while typing in the note", async () => {
    const bodies: { liked: boolean }[] = [];
    let cards = [room(1), room(2), room(3)];
    fakeApi({
      "/api/subletters/7/deck": () => deck(cards),
      "/api/subletters/7/swipes": (_: string, init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as { listing_id: number; liked: boolean };
        bodies.push(body);
        cards = cards.filter((c) => c.listing_id !== body.listing_id);
        return { ok: true, message: "ok", next_step: "", data: {} };
      },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    fireEvent.keyDown(screen.getByRole("textbox", { name: /Note with your like/ }), { key: "ArrowRight" });
    expect(bodies).toHaveLength(0);
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    await waitFor(() => expect(cardName()).toBe("Swipe card: Place 2"));
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    await waitFor(() => expect(bodies.map((b) => b.liked)).toEqual([true, false]));
  });

  it("a refusal brings the card back and shows what to do next (R-UX-01)", async () => {
    fakeApi({
      "/api/subletters/7/deck": deck([room(1), room(2)]),
      "/api/subletters/7/swipes": { ok: false, message: "Verify your school email before you swipe.", next_step: "Verify your school email first (it must end in .edu)." },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Verify your school email before you swipe.");
    expect(alert).toHaveTextContent("it must end in .edu");
    expect(cardName()).toBe("Swipe card: Place 1");
    expect(isHeldBack("match_created")).toBe(false);
  });

  it("a like that matches calls onMatch and holds back this window's match toast", async () => {
    const onMatch = vi.fn();
    fakeApi({
      "/api/subletters/7/deck": deck([room(1), room(2)]),
      "/api/subletters/7/swipes": { ok: true, message: "It's a match!", next_step: "", data: { matched: true, match_id: 55 } },
    });
    renderDeck(onMatch);
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(onMatch).toHaveBeenCalledWith({ matchId: 55, other: "Host1", place: "Place 1" }));
    expect(isHeldBack("match_created")).toBe(true);
  });

  it("keeps the card on top while the deck re-ranks under it, and lets go on a ranking-mode switch (F11)", async () => {
    let current = deck([room(1), room(2), room(3)]);
    fakeApi({ "/api/subletters/7/deck": () => current });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MotionConfig reducedMotion="always">
          <SwipeDeck userId={7} reasons={REASONS} noteMax={140} noteDefault="" onMatch={vi.fn()} empty={() => null} />
        </MotionConfig>
      </QueryClientProvider>,
    );
    await screen.findByTestId("swipe-card");
    expect(cardName()).toBe("Swipe card: Place 1");
    current = deck([room(3), room(1), room(2)]);
    await act(() => client.invalidateQueries());
    await waitFor(() => expect(within(screen.getByRole("list", { name: "Up next" })).getAllByRole("listitem")[0]).toHaveTextContent("Place 3"));
    expect(cardName()).toBe("Swipe card: Place 1"); // held in place
    current = deck([room(3), room(1), room(2)], { mode: "rules", mode_label: "Ranked by: rules (model unavailable)" });
    await act(() => client.invalidateQueries());
    await waitFor(() => expect(cardName()).toBe("Swipe card: Place 3"));
    expect(screen.getByText("Ranked by: rules (model unavailable)")).toBeInTheDocument();
  });

  it("L5 the learning bar shows the count and the CF weight; a moved Up next row shows its move", async () => {
    let current = deck([room(1), room(2), room(3), room(4)]);
    fakeApi({
      "/api/subletters/7/deck": () => current,
      "/api/subletters/7/swipes": () => {
        current = deck([room(4, { reasons: [{ feature: "cf", text: "Because you liked the room in Brighton", value: 1 }] }), room(2), room(3)], {
          n_swipes: 1,
          cf_weight: 1 / 11,
        });
        return { ok: true, message: "Liked.", next_step: "", data: {} };
      },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    expect(screen.getByText("0")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(screen.getByRole("progressbar", { name: "Weight of your swipe history" })).toHaveAttribute("aria-valuenow", "9"));
    expect(screen.getByRole("region", { name: "Learning from your swipes" })).toHaveTextContent("Learning from your swipes: 1");
    expect(cardName()).toBe("Swipe card: Place 4");
    expect(screen.getByText("Because you liked the room in Brighton").closest(".chip")).toHaveClass("chip--cf");
    expect(screen.getByRole("listitem", { name: /Place 2.*moved down 1/ })).toBeInTheDocument();
  });

  it("posts today's top pick once when the deck says it is new (S1)", async () => {
    const posts: unknown[] = [];
    fakeApi({
      "/api/subletters/7/deck": deck([room(1, { top_pick: true })], { top_pick_id: 1, top_pick_is_new: true }),
      "/api/top-pick": (_: string, init?: RequestInit) => {
        posts.push(JSON.parse(String(init?.body)));
        return { ok: true, message: "ok", next_step: "", data: {} };
      },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    await waitFor(() => expect(posts).toEqual([{ kind: "subletter", owner_id: 7, target_id: 1 }]));
  });

  it("the keys leave the deck alone while the match overlay is open", async () => {
    const posts: unknown[] = [];
    fakeApi({
      "/api/subletters/7/deck": deck([room(1), room(2)]),
      "/api/subletters/7/swipes": () => {
        posts.push(1);
        return { ok: true, message: "ok", next_step: "", data: {} };
      },
    });
    renderDeck(vi.fn(), "", true);
    await screen.findByTestId("swipe-card");
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    await new Promise((done) => setTimeout(done, 20));
    expect(posts).toHaveLength(0);
  });

  it("a deck read that still holds the swiped room never pins the next card (review round 1)", async () => {
    let current = deck([room(1), room(2), room(3)]);
    let release: () => void = () => undefined;
    fakeApi({
      "/api/subletters/7/deck": () => current,
      "/api/subletters/7/swipes": () =>
        new Promise((done) => {
          release = () => done({ ok: true, message: "Liked.", next_step: "", data: {} });
        }),
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MotionConfig reducedMotion="always">
          <SwipeDeck userId={7} reasons={REASONS} noteMax={140} noteDefault="" onMatch={vi.fn()} empty={() => null} />
        </MotionConfig>
      </QueryClientProvider>,
    );
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    // A refresh from another window lands before the swipe is recorded: the old order, room 1 in it.
    await act(() => client.invalidateQueries());
    expect(screen.queryByTestId("swipe-card")).toBeNull();
    current = deck([room(3), room(2)]);
    await act(async () => release());
    await waitFor(() => expect(cardName()).toBe("Swipe card: Place 3"));
  });

  it("a liked detail is dropped when the card on top changes without a swipe (F11)", async () => {
    let current = deck([room(1), room(2)]);
    fakeApi({ "/api/subletters/7/deck": () => current });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MotionConfig reducedMotion="always">
          <SwipeDeck userId={7} reasons={REASONS} noteMax={140} noteDefault="" onMatch={vi.fn()} empty={() => null} />
        </MotionConfig>
      </QueryClientProvider>,
    );
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "Furnished" }));
    expect(screen.getByText(/liking: Furnished/)).toBeInTheDocument();
    current = deck([room(2), room(1)], { mode: "rules", mode_label: "Ranked by: rules (model unavailable)" });
    await act(() => client.invalidateQueries());
    await waitFor(() => expect(cardName()).toBe("Swipe card: Place 2"));
    expect(screen.queryByText(/liking: Furnished/)).toBeNull();
    expect(screen.getByRole("button", { name: "Furnished" })).toHaveAttribute("aria-pressed", "false");
  });

  it("a refused top-pick post is tried again on the next deck read", async () => {
    let answers = 0;
    fakeApi({
      "/api/subletters/7/deck": deck([room(1, { top_pick: true })], { top_pick_id: 1, top_pick_is_new: true }),
      "/api/top-pick": () => {
        answers += 1;
        return answers === 1 ? { ok: false, message: "A scenario is loading right now.", next_step: "" } : { ok: true, message: "ok", next_step: "", data: {} };
      },
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <SwipeDeck userId={7} reasons={REASONS} noteMax={140} noteDefault="" onMatch={vi.fn()} empty={() => null} />
      </QueryClientProvider>,
    );
    await waitFor(() => expect(answers).toBe(1));
    await act(() => client.invalidateQueries());
    await waitFor(() => expect(answers).toBe(2));
  });

  it("a like note default that arrives after the deck still prefills the untouched note", async () => {
    fakeApi({ "/api/subletters/7/deck": deck([room(1)]) });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const deckWith = (note: string) => (
      <QueryClientProvider client={client}>
        <SwipeDeck userId={7} reasons={REASONS} noteMax={140} noteDefault={note} onMatch={vi.fn()} empty={() => null} />
      </QueryClientProvider>
    );
    const view = render(deckWith(""));
    const input = await screen.findByRole("textbox", { name: /Note with your like/ });
    view.rerender(deckWith("Quiet, tidy, on co-op at a biotech."));
    expect(input).toHaveValue("Quiet, tidy, on co-op at a biotech.");
  });

  it("prefills a cast persona's like note (Fill demo values)", async () => {
    fakeApi({ "/api/subletters/7/deck": deck([room(1)]) });
    renderDeck(vi.fn(), "Quiet, tidy, on co-op at a biotech.");
    expect(await screen.findByRole("textbox", { name: /Note with your like/ })).toHaveValue("Quiet, tidy, on co-op at a biotech.");
  });
});

describe("S5 hold back and the match overlay", () => {
  it("holds a kind back until released or expired", () => {
    holdBack("match_created", 1000);
    expect(isHeldBack("match_created")).toBe(true);
    releaseHoldBack("match_created");
    expect(isHeldBack("match_created")).toBe(false);
    holdBack("x", -1);
    expect(isHeldBack("x")).toBe(false);
  });

  it("shows both initials, the title and the two buttons; Escape keeps swiping", async () => {
    const keep = vi.fn();
    const chat = vi.fn();
    wrap(<MatchOverlay me="Leo" other="Maya" place="Mission Hill" onOpenChat={chat} onKeepSwiping={keep} />);
    const dialog = screen.getByRole("dialog", { name: "It's a match!" });
    expect(dialog).toHaveTextContent("LE");
    expect(dialog).toHaveTextContent("MA");
    expect(within(dialog).getByRole("button", { name: "Open chat" })).toHaveFocus();
    await userEvent.click(within(dialog).getByRole("button", { name: "Open chat" }));
    expect(chat).toHaveBeenCalled();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(keep).toHaveBeenCalled();
  });

  it("with motion on, the overlay fires a coral and sage confetti burst (reduced motion: none)", async () => {
    const confetti = (await import("canvas-confetti")).default as unknown as ReturnType<typeof vi.fn>;
    confetti.mockClear();
    wrap(<MatchOverlay me="Leo" other="Maya" place="Mission Hill" onOpenChat={vi.fn()} onKeepSwiping={vi.fn()} />, "never");
    expect(confetti).toHaveBeenCalledWith(expect.objectContaining({ colors: expect.arrayContaining(["#e8735a", "#5e9b6e"]) }));
    confetti.mockClear();
    wrap(<MatchOverlay me="Leo" other="Maya" place="Mission Hill" onOpenChat={vi.fn()} onKeepSwiping={vi.fn()} />, "always");
    expect(confetti).not.toHaveBeenCalled();
  });

  it("SwipeButtons: the pass tray can be cancelled", async () => {
    const pass = vi.fn();
    render(<SwipeButtons reasons={REASONS} onPass={pass} onLike={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "✕ Pass" }));
    expect(screen.getByRole("group", { name: "Why pass? (optional)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("group", { name: "Why pass? (optional)" })).toBeNull();
    expect(pass).not.toHaveBeenCalled();
  });
});

const OPTIONS = {
  periods: [
    { key: "spring_2027", label: "Jan 4 to Jun 26, 2027", start: "2027-01-04", end: "2027-06-26" },
    { key: "summer_2027", label: "May 10 to Aug 20, 2027", start: "2027-05-10", end: "2027-08-20" },
    { key: "fall_2027", label: "Jul 6 to Dec 18, 2027", start: "2027-07-06", end: "2027-12-18" },
  ],
  budget: { min: 1000, max: 2200, step: 50 },
  audience_names: ["Jamie", "Robin", "Quinn"],
  audience_default_email: "audience.demo@bu.edu",
  work_areas: [
    { value: "kendall_square", label: "Kendall Square" },
    { value: "longwood", label: "Longwood Medical Area" },
  ],
  subletter_questions: {
    bedtime: [
      { value: "before_11", label: "before 11" },
      { value: "11_to_1", label: "11 to 1" },
    ],
    smoking: [
      { value: "no", label: "non-smoker" },
      { value: "yes", label: "smoker" },
    ],
  },
  default_answers: { bedtime: "11_to_1", smoking: "no" },
  needs_furnished: ["yes", "no", "any"],
  pass_reasons: REASONS,
  like_note_max_chars: 140,
  message_max_chars: 500,
} as unknown as FormOptions;

const DEMO = {
  audience: {
    display_name: "Quinn",
    email: "audience.demo@bu.edu",
    period_key: "summer_2027",
    budget: 1300,
    work_area: "longwood",
    answers: { bedtime: "before_11", smoking: "no" },
    needs_furnished: "any",
    wants_private_bath: true,
  },
  audience_bad_email: "audience.demo@example.com",
  signup: {},
  request: {},
  answers: {},
  retry_email: {},
  like_note: {},
  chat: {},
};

describe("S5 New audience profile (L2, L3)", () => {
  it("offers only the fixed values, fills the demo values and creates the profile", async () => {
    let sent: Record<string, unknown> | null = null;
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/demo-values": DEMO,
      "/api/audience": (_: string, init?: RequestInit) => {
        sent = JSON.parse(String(init?.body)) as Record<string, unknown>;
        return { ok: true, message: "School email confirmed.", next_step: "", data: { user_id: 42, check: "pass" } };
      },
    });
    const onCreated = vi.fn();
    wrap(<AudienceForm onCreated={onCreated} />);
    const names = await screen.findByRole("group", { name: "First name" });
    expect(within(names).getAllByRole("radio").map((r) => (r as HTMLInputElement).value)).toEqual(["Jamie", "Robin", "Quinn"]);
    expect(screen.queryByRole("textbox", { name: "First name" })).toBeNull();
    expect(within(screen.getByRole("group", { name: "Co-op period" })).getAllByRole("radio")).toHaveLength(3);
    const slider = screen.getByRole("slider", { name: "Max monthly budget" });
    expect(slider).toHaveAttribute("min", "1000");
    expect(slider).toHaveAttribute("max", "2200");
    expect(slider).toHaveAttribute("step", "50");
    expect(screen.queryByText(/step-free/i)).toBeNull();
    fireEvent.change(slider, { target: { value: "1650" } });
    expect(screen.getByText("$1,650")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Use a non-school email (shows the failed check)" }));
    expect(screen.getByRole("textbox", { name: "School email" })).toHaveValue("audience.demo@example.com");
    await userEvent.click(screen.getByRole("button", { name: "Fill demo values" }));
    expect(screen.getByRole("radio", { name: "Quinn" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "May 10 to Aug 20, 2027" })).toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Create profile" }));
    await waitFor(() => expect(onCreated).toHaveBeenCalledWith(42, expect.objectContaining({ ok: true })));
    expect(sent).toEqual({
      display_name: "Quinn",
      email: "audience.demo@bu.edu",
      period_key: "summer_2027",
      budget: 1300,
      work_area: "longwood",
      answers: { bedtime: "before_11", smoking: "no" },
      needs_furnished: "any",
      wants_private_bath: true,
    });
  });

  it("a refusal that created nothing shows its next step", async () => {
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/demo-values": DEMO,
      "/api/audience": { ok: false, message: "Pick a name from the list.", next_step: "Use the form's choices.", data: {} },
    });
    const onCreated = vi.fn();
    wrap(<AudienceForm onCreated={onCreated} />);
    await userEvent.click(await screen.findByRole("button", { name: "Create profile" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use the form's choices.");
    expect(onCreated).not.toHaveBeenCalled();
  });
});

const REQUEST = {
  start_date: "2027-01-04",
  end_date: "2027-06-26",
  budget: 700,
  work_area: "back_bay",
  work_area_name: "Back Bay",
  needs_furnished: "any",
  wants_private_bath: false,
  needs_step_free: false,
  waitlisted: false,
  answers: {},
};

describe("S5 no-match state (F10)", () => {
  it("says what happened, offers to widen and joins the waitlist", async () => {
    let waitlisted = false;
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/subletters/9/around-boston": { has_request: true, count: 3, flagged: 3, headline: "", deck_end_text: "Nothing left on Roomr right now.", entries: [] },
      "/api/subletters/9/waitlist": () => {
        waitlisted = true;
        return { ok: true, message: "You're on the waitlist.", next_step: "We'll alert you here.", data: {} };
      },
    });
    const view = wrap(<NoMatch userId={9} deck={deck([])} request={{ ...REQUEST, waitlisted }} onAroundBoston={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "No rooms match yet." })).toBeInTheDocument();
    expect(screen.getByText("You can: Widen your budget · Pick a different work area or dates · Join the waitlist")).toBeInTheDocument();
    expect(await screen.findByText("Nothing left on Roomr right now.")).toBeInTheDocument();
    expect(screen.getByText("Now: up to $700/month, working at Back Bay.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Join waitlist" }));
    await waitFor(() => expect(waitlisted).toBe(true));
    view.rerender(
      <QueryClientProvider client={new QueryClient()}>
        <NoMatch userId={9} deck={deck([])} request={{ ...REQUEST, waitlisted: true }} onAroundBoston={vi.fn()} />
      </QueryClientProvider>,
    );
    expect(screen.getByText(WAITLISTED)).toBeInTheDocument();
  });
});

function external(key: string, over: Partial<ExternalMatch["card"]> = {}, invited = false): ExternalMatch {
  return {
    card: {
      key,
      neighborhood: "Medford",
      room_type: "private_room",
      rent: 900,
      start_date: "2026-12-23",
      end_date: "2027-07-01",
      dates_text: "Dec 23, 2026 to Jul 1, 2027",
      beds: 1,
      baths: 1,
      facts: ["Furnished"],
      nearest_station: "Medford/Tufts",
      transit_text: "About 6 min walk to Medford/Tufts (estimate)",
      seen_date: "2026-12-01",
      seen_text: "Seen Dec 1, 2026",
      sources: ["Tufts portal", "Craigslist"],
      original_post_note: "Original post on Tufts portal (link hidden in the demo)",
      badge: "Unverified · not on Roomr",
      facts_badge: "Real listing · room facts only",
      price_check: "pass",
      price_reference_text: "Similar rooms in Medford: median $1,175 (from 6 listings)",
      price_flag: null,
      price_flag_detail: null,
      generated_description: "Private room in a shared apartment in Medford.",
      photos: [],
      ...over,
    },
    fit: 0.91,
    fit_pct: 91,
    fit_label: "Fit on dates, price and commute only",
    fit_parts: {},
    date_overlap_frac: 1,
    warning: null,
    commute_min: 34,
    commute_label: "34 min to Kendall Square (estimate)",
    under_budget: 400,
    invited,
  };
}

describe("S5 Around Boston (L5b, R-AGG-01)", () => {
  it("shows unverified cards with sources, the fit label, the price check, and the invite", async () => {
    let invited = false;
    fakeApi({
      "/api/subletters/7/around-boston": () => ({
        has_request: true,
        count: 2,
        flagged: 1,
        headline: "2 more rooms elsewhere fit your dates and budget (1 flagged as possible scams)",
        deck_end_text: "",
        fit_label: "Fit on dates, price and commute only",
        badge: "Unverified · not on Roomr",
        entries: [
          external("ext-a", {}, invited),
          external("ext-b", { price_check: "fail", price_flag: "Price far below area median: possible scam", price_flag_detail: "74% below." }),
        ],
      }),
      "/api/subletters/7/external-invites": () => {
        invited = true;
        return { ok: true, message: "Invite sent.", next_step: "", data: {} };
      },
    });
    wrap(<AroundBoston userId={7} />);
    expect(await screen.findByText("2 more rooms elsewhere fit your dates and budget (1 flagged as possible scams)")).toBeInTheDocument();
    const [first, second] = screen.getAllByRole("article");
    if (!first || !second) throw new Error("two cards");
    expect(within(first).getByText("Unverified · not on Roomr")).toBeInTheDocument();
    expect(within(first).getByText("Real listing · room facts only")).toBeInTheDocument();
    expect(within(first).getByText("Tufts portal")).toBeInTheDocument();
    expect(within(first).getByText("Craigslist")).toBeInTheDocument();
    expect(within(first).getByText("Fit on dates, price and commute only")).toBeInTheDocument();
    expect(within(first).queryByText(/match/i)).toBeNull();
    expect(within(first).getByText("Price check passed")).toBeInTheDocument();
    expect(within(first).getByText(/Seen Dec 1, 2026/)).toBeInTheDocument();
    expect(within(first).queryByRole("link", { name: /http/ })).toBeNull();
    expect(within(second).getByText("Price far below area median: possible scam").closest(".chip")).toHaveClass("chip--flag");
    await userEvent.click(within(first).getByRole("button", { name: "Ask them to join Roomr" }));
    expect(await within(first).findByText(INVITE_SENT)).toBeInTheDocument();
  });
});
