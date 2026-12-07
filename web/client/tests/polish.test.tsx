import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig, MotionGlobalConfig } from "framer-motion";
import { useState, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import indexHtml from "../index.html?raw";
import favicon from "../public/favicon.svg?raw";
import type { ListingCard, ListingDeck } from "../src/api/client";
import { App } from "../src/App";
import { AnnouncerProvider, useAnnounce } from "../src/design/Announcer";
import { NewRow, NewRows } from "../src/design/NewRow";
import { ToastProvider } from "../src/design/Toast";
import { Wordmark } from "../src/design/Wordmark";
import { MatchOverlay } from "../src/features/swipe/MatchOverlay";
import { SwipeDeck } from "../src/features/swipe/SwipeDeck";
import { arrivals } from "../src/features/swipe/threshold";
import { STRIP_COUNT, UpNext, UpNextStrip } from "../src/features/swipe/UpNext";
import { useChartScale } from "../src/windows/Admin/charts";
import { fakeApi, health, LIVE_TOP } from "./fakeApi";

vi.mock("canvas-confetti", () => ({ default: vi.fn() }));

afterEach(() => {
  window.history.replaceState(null, "", "/");
});

function wrap(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="always">
        <ToastProvider>
          <AnnouncerProvider>{ui}</AnnouncerProvider>
        </ToastProvider>
      </MotionConfig>
    </QueryClientProvider>,
  );
}

const log = () => screen.getByRole("log", { name: "Announcements" });

describe("S9 favicon and wordmark", () => {
  it("index.html links the SVG favicon and a cream theme color", () => {
    expect(indexHtml).toContain('<link rel="icon" type="image/svg+xml" href="/favicon.svg" />');
    expect(indexHtml).toContain('<meta name="theme-color" content="#fbf6ef" />');
  });

  it("the favicon is the Roomr mark: a coral tile with a cream house, and no external reference", () => {
    expect(favicon).toContain("<title>Roomr</title>");
    expect(favicon).toContain('fill="#E8735A"');
    expect(favicon).toContain('fill="#FBF6EF"');
    expect(favicon).not.toMatch(/https?:\/\/(?!www\.w3\.org\/2000\/svg)/); // offline: no linked assets
  });

  it("the wordmark is the decorative mark plus the name", () => {
    render(<Wordmark />);
    const word = screen.getByText("Roomr");
    expect(word).toHaveClass("wordmark");
    const mark = word.querySelector("svg");
    expect(mark).toHaveAttribute("aria-hidden", "true");
  });
});

describe("S9 announcer (aria-live)", () => {
  function Speaker({ lines }: { lines: string[] }) {
    const announce = useAnnounce();
    const [i, setI] = useState(0);
    return (
      <button type="button" onClick={() => setI((n) => (announce(lines[n % lines.length] ?? ""), n + 1))}>
        say {i}
      </button>
    );
  }

  it("is one polite log that adds each line, repeats included, and keeps the last three", async () => {
    render(
      <AnnouncerProvider>
        <Speaker lines={["One.", "One.", "Two.", "Three."]} />
      </AnnouncerProvider>,
    );
    expect(log()).toHaveAttribute("aria-live", "polite");
    expect(log()).toHaveClass("visually-hidden");
    for (let n = 0; n < 2; n++) await userEvent.click(screen.getByRole("button"));
    expect(within(log()).getAllByText("One.")).toHaveLength(2);
    for (let n = 0; n < 3; n++) await userEvent.click(screen.getByRole("button"));
    expect(log().querySelectorAll("p")).toHaveLength(3);
    expect(log()).toHaveTextContent("Two.Three.One.");
  });
});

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
    facts: [],
    generated_description: "Private room.",
    listing_text: null,
    roommate_names: ["Sam"],
    household: {},
    sublessor_id: 100 + id,
    sublessor_name: `Host${id}`,
    sublessor_school: "Northeastern University",
    sublessor_verified: true,
    badge: "Synthetic · real room facts",
    match_score: 0.8,
    match_pct: 90 - id,
    reasons: [],
    watchouts: [],
    warning: null,
    commute_label: "20 min to Kendall Square (estimate)",
    top_pick: false,
    scores: {},
    reasons_text: "",
    trust: { caption: "Simulated.", passed: true, steps: [] },
    photo_start: 0,
    photos: [],
    ...over,
  };
}

function deck(cards: ListingCard[]): ListingDeck {
  return {
    mode: "hybrid",
    mode_label: "Ranked by: hybrid model",
    n_swipes: 0,
    cf_weight: 0,
    top_pick_id: null,
    top_pick_is_new: false,
    empty_message: cards.length ? null : "No rooms match yet.",
    next_steps: [],
    failed_checks: {},
    cards,
  };
}

function renderDeck() {
  return wrap(
    <SwipeDeck userId={7} reasons={[]} noteMax={140} noteDefault="" onMatch={vi.fn()} empty={() => <p>EMPTY</p>} />,
  );
}

describe("S9 swipe results are announced", () => {
  it("a like says what happened, then the re-ranked deck's next card", async () => {
    let current = deck([room(1), room(2), room(3)]);
    fakeApi({
      "/api/subletters/7/deck": () => current,
      "/api/subletters/7/swipes": () => {
        current = deck([room(3), room(2)]);
        return { ok: true, message: "Liked.", next_step: "", data: {} };
      },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(log()).toHaveTextContent("Liked the room in Place 1."));
    await waitFor(() => expect(log()).toHaveTextContent("Next: Place 3, $1,003 a month, 87% match."));
  });

  it("a match says so; the last pass says the deck ran out", async () => {
    let current = deck([room(1)]);
    fakeApi({
      "/api/subletters/7/deck": () => current,
      "/api/subletters/7/swipes": () => {
        current = deck([]);
        return { ok: true, message: "It's a match!", next_step: "", data: { matched: true, match_id: 9 } };
      },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(log()).toHaveTextContent("Liked the room in Place 1. It's a match with Host1!"));
    await waitFor(() => expect(log()).toHaveTextContent("No more rooms on Roomr right now."));
  });

  it("a refused swipe announces nothing (the refusal is an alert) and the card stays", async () => {
    fakeApi({
      "/api/subletters/7/deck": deck([room(1), room(2)]),
      "/api/subletters/7/swipes": { ok: false, message: "Verify your school email before you swipe.", next_step: "Check it again." },
    });
    renderDeck();
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Verify your school email");
    expect(log()).toBeEmptyDOMElement();
  });
});

describe("S9 Up next: moves, new cards, the narrow strip", () => {
  const items = [1, 2, 3, 4, 5].map((id) => ({ id, title: `Place ${id}`, detail: "$1,000", spoken: "$1,000 a month", pct: 80 - id }));

  it("arrivals() finds cards new to the deck, and nothing on the first read", () => {
    expect([...arrivals(null, [1, 2])]).toEqual([]);
    expect([...arrivals([1, 2, 3], [4, 1, 3, 5])]).toEqual([4, 5]);
  });

  it("marks a new card 'New' and flashes moved rows by direction", () => {
    render(<UpNext items={items} moves={new Map([[2, 1], [3, -2]])} arrivals={new Set([5])} />);
    const list = screen.getByRole("list", { name: "Up next" });
    expect(within(list).getByRole("listitem", { name: /Place 5.*, new$/ })).toHaveClass("upnext__row--new");
    expect(within(list).getByText("New")).toBeInTheDocument();
    expect(within(list).getByRole("listitem", { name: /Place 2.*moved up 1/ })).toHaveClass("upnext__row--up");
    expect(within(list).getByRole("listitem", { name: /Place 3.*moved down 2/ })).toHaveClass("upnext__row--down");
    expect(within(list).getByRole("listitem", { name: /Place 1, \$1,000 a month, 79% match$/ })).toHaveClass("upnext__row");
  });

  it("the strip shows the next three with their moves and stays out of the accessibility tree", () => {
    render(<UpNextStrip items={items} moves={new Map([[1, 2]])} arrivals={new Set([3])} />);
    const strip = screen.getByTestId("upnext-strip");
    expect(strip).toHaveAttribute("aria-hidden", "true");
    expect(strip.querySelectorAll("li")).toHaveLength(STRIP_COUNT);
    expect(strip).toHaveTextContent("Up next");
    expect(strip.querySelector(".upstrip__item--up")).toHaveTextContent("Place 1");
    expect(strip.querySelector(".upstrip__item--new")).toHaveTextContent("Place 3");
    expect(strip).not.toHaveTextContent("Place 4");
  });

  it("the deck marks a room that appears between reads as New, and the first read marks none", async () => {
    let current = deck([room(1), room(2), room(3)]);
    fakeApi({ "/api/subletters/7/deck": () => current });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MotionConfig reducedMotion="always">
          <SwipeDeck userId={7} reasons={[]} noteMax={140} noteDefault="" onMatch={vi.fn()} empty={() => null} />
        </MotionConfig>
      </QueryClientProvider>,
    );
    await screen.findByTestId("swipe-card");
    expect(screen.queryByText("New")).toBeNull();
    current = deck([room(1), room(9), room(2), room(3)]);
    await act(() => client.invalidateQueries());
    const list = screen.getByRole("list", { name: "Up next" });
    await waitFor(() => expect(within(list).getByRole("listitem", { name: /Place 9.*, new$/ })).toBeInTheDocument());
  });
});

describe("S9 new rows animate in", () => {
  it("rows present at first show at once; a later row mounts with the enter animation", () => {
    function List({ ids }: { ids: number[] }) {
      return (
        <MotionConfig reducedMotion="never">
          <ul>
            <NewRows>
              {ids.map((id) => (
                <NewRow key={id} label={`row ${id}`}>
                  {id}
                </NewRow>
              ))}
            </NewRows>
          </ul>
        </MotionConfig>
      );
    }
    MotionGlobalConfig.skipAnimations = false; // jsdom: sample the enter animation's first frame
    try {
      const { rerender } = render(<List ids={[1]} />);
      const first = screen.getByRole("listitem", { name: "row 1" });
      expect(first.style.opacity === "" || Number(first.style.opacity) === 1).toBe(true); // no enter animation on first view
      rerender(<List ids={[2, 1]} />);
      const added = screen.getByRole("listitem", { name: "row 2" });
      expect(Number(added.style.opacity)).toBeLessThan(1); // starts faded and above its place
      expect(added.style.transform).toMatch(/translateY\(-10px\)/);
      expect(first.style.opacity === "" || Number(first.style.opacity) === 1).toBe(true);
    } finally {
      MotionGlobalConfig.skipAnimations = true;
    }
  });
});

describe("S9 match overlay keeps the keyboard inside and gives focus back", () => {
  function Host() {
    const [open, setOpen] = useState(false);
    return (
      <>
        <button type="button" onClick={() => setOpen(true)}>
          ♥ Like
        </button>
        {open && <MatchOverlay me="Quinn" other="Maya" place="Mission Hill" onOpenChat={() => setOpen(false)} onKeepSwiping={() => setOpen(false)} />}
      </>
    );
  }

  it("Tab and Shift+Tab cycle through Open chat and Keep swiping; closing returns focus to Like", async () => {
    render(
      <MotionConfig reducedMotion="always">
        <Host />
      </MotionConfig>,
    );
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    const open = screen.getByRole("button", { name: "Open chat" });
    const keep = screen.getByRole("button", { name: "Keep swiping" });
    expect(open).toHaveFocus();
    await userEvent.tab();
    expect(keep).toHaveFocus();
    await userEvent.tab();
    expect(open).toHaveFocus(); // wraps, never reaches the page behind
    await userEvent.tab({ shift: true });
    expect(keep).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("button", { name: "♥ Like" })).toHaveFocus();
  });

  it("when the Like button it came from was replaced (the deck's next card), focus goes to the new one", async () => {
    function Deck() {
      const [card, setCard] = useState(1);
      const [open, setOpen] = useState(false);
      return (
        <main id="main" tabIndex={-1}>
          <button
            key={card}
            type="button"
            data-swipe-like=""
            onClick={() => {
              setCard((c) => c + 1); // the deck keys its buttons by card, so they remount
              setOpen(true);
            }}
          >
            ♥ Like
          </button>
          {open && <MatchOverlay me="Quinn" other="Maya" place="Mission Hill" onOpenChat={() => setOpen(false)} onKeepSwiping={() => setOpen(false)} />}
        </main>
      );
    }
    render(
      <MotionConfig reducedMotion="always">
        <Deck />
      </MotionConfig>,
    );
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    expect(screen.getByRole("button", { name: "Open chat" })).toHaveFocus();
    await userEvent.click(screen.getByRole("button", { name: "Keep swiping" }));
    expect(screen.getByRole("button", { name: "♥ Like" })).toHaveFocus();
  });

  it("Tab after a click on the backdrop still lands inside the dialog", async () => {
    render(
      <MotionConfig reducedMotion="always">
        <Host />
      </MotionConfig>,
    );
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await userEvent.click(screen.getByRole("heading", { name: "It's a match!" })); // focus falls to the body
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Open chat" })).toHaveFocus();
  });
});

describe("S9 skip link", () => {
  it("is the first Tab stop and moves focus to the main area without touching the URL", async () => {
    fakeApi({ "/api/health": health(LIVE_TOP) });
    window.history.replaceState(null, "", "/?role=admin&tab=dashboard");
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <App
          liveDeps={{
            openStream: null,
            channel: null,
            locks: null,
            fetchSignature: async () => ({ generation: "g1", scenario: "LIVE", event_id: 1, reset: false, initial: true, events: [] }),
          }}
        />
      </QueryClientProvider>,
    );
    await userEvent.tab();
    const skip = screen.getByRole("link", { name: "Skip to main content" });
    expect(skip).toHaveFocus();
    await userEvent.click(skip);
    expect(screen.getByRole("main")).toHaveFocus();
    expect(window.location.search).toBe("?role=admin&tab=dashboard");
    expect(window.location.hash).toBe("");
  });
});

describe("S9 charts follow Presenter zoom", () => {
  function Probe() {
    const scale = useChartScale();
    return (
      <p>
        {scale.font} {scale.px(190)}
      </p>
    );
  }

  it("chart text is 14 px, or 18 px with axis widths times 1.25 under Presenter zoom", () => {
    const { unmount } = render(<Probe />);
    expect(screen.getByText("14 190")).toBeInTheDocument();
    unmount();
    window.history.replaceState(null, "", "/?role=admin&zoom=1");
    render(<Probe />);
    expect(screen.getByText("18 238")).toBeInTheDocument();
  });
});
