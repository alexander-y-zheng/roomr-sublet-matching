import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig } from "framer-motion";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DemoValues, FormOptions, LandlordOption, Listing, Match, SubletterCard, SubletterDeck as Deck } from "../src/api/client";
import { ToastProvider } from "../src/design/Toast";
import { DealCard, ROOMMATE_DECLINED } from "../src/features/deals/DealCard";
import { useMatchNews } from "../src/features/deals/MatchBanner";
import { isHeldBack, resetHoldBack } from "../src/features/notifications/holdBack";
import { SubletterCard as PersonCard } from "../src/features/people/SubletterCard";
import { MATCH_KIND } from "../src/features/swipe/SwipeDeck";
import { LikesYou } from "../src/windows/Sublessor/LikesYou";
import { demoListing, leaseEndFor, ListingForm, listingBody, listingDefaults } from "../src/windows/Sublessor/ListingForm";
import { ReviewPanel } from "../src/windows/Sublessor/Review";
import { Spotlight } from "../src/windows/Sublessor/Spotlight";
import { StatusCard } from "../src/windows/Sublessor/StatusCard";
import { SubletterDeck } from "../src/windows/Sublessor/SubletterDeck";
import { pickListing } from "../src/windows/Sublessor/SublessorWindow";
import { fakeApi } from "./fakeApi";

vi.mock("canvas-confetti", () => ({ default: vi.fn() }));

afterEach(() => {
  window.history.replaceState(null, "", "/");
  resetHoldBack();
});

function wrap(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MotionConfig reducedMotion="always">
        <ToastProvider>{ui}</ToastProvider>
      </MotionConfig>
    </QueryClientProvider>,
  );
}

const body = (init?: RequestInit) => JSON.parse(String(init?.body)) as Record<string, unknown>;
const ok = (message: string, data: Record<string, unknown> = {}) => ({ ok: true, message, next_step: "", data });

const STUDENT = {
  caption: "Simulated checks.",
  passed: true,
  steps: [{ key: "student" as const, label: "Student verified", status: "pass" as const, detail: "School email confirmed." }],
};

const LISTING_CHAIN = {
  caption: "Simulated checks.",
  passed: false,
  steps: [
    { key: "owner" as const, label: "Owner verified (deed + city record)", status: "pass" as const, detail: "" },
    { key: "tenant" as const, label: "Tenant confirmed by owner", status: "pending" as const, detail: "Waits for the landlord's approval." },
    { key: "student" as const, label: "Student verified", status: "pass" as const, detail: "" },
  ],
};

function person(id: number, over: Partial<SubletterCard> = {}): SubletterCard {
  return {
    user_id: id,
    first_name: `Sub${id}`,
    school: "Drexel University",
    verified: true,
    badge: "Synthetic",
    is_audience: false,
    start_date: "2027-01-03",
    end_date: "2027-06-30",
    answers: { Bedtime: "11 to 1", Tidiness: "very tidy" },
    note: null,
    match_score: 0.8,
    match_pct: 90 - id,
    reasons: [
      { feature: "bedtime_match", text: "Same bedtime", value: "11_to_1" },
      { feature: "coverage_frac", text: "Takes your whole sublet period", value: 1 },
    ],
    watchouts: [{ feature: "noise_diff", text: "Different noise levels (lively vs quiet)", value: 2 }],
    warning: null,
    top_pick: false,
    scores: {},
    reasons_text: "",
    trust: STUDENT,
    ...over,
  } as SubletterCard;
}

function listing(over: Partial<Listing> = {}): Listing {
  return {
    id: 5,
    sublessor_id: 9,
    neighborhood: "Mission Hill",
    rent: 1150,
    start_date: "2027-01-02",
    end_date: "2027-06-30",
    dates_adjusted: false,
    status: "live",
    headline: "Your listing is live.",
    next_step: "",
    can_resend: false,
    landlord_company: "Northline Properties",
    landlord_verified: true,
    badge: "Synthetic",
    facts: ["Furnished"],
    description: "Private room in a 3-bedroom apartment.",
    listing_text: null,
    roommates: ["Priya", "Sam"],
    household: { Bedtime: "11 to 1" },
    price_text: null,
    is_live: true,
    lease_on_file: true,
    lease_end: "2027-08-31",
    tenant_confirmed_at: "2026-12-08T09:00:00",
    trust: LISTING_CHAIN,
    photos: [],
    ...over,
  } as Listing;
}

function match(over: Partial<Match> = {}): Match {
  return {
    id: 11,
    status: "matched",
    status_label: "Matched",
    cancel_reason: null,
    cancel_text: null,
    listing_id: 5,
    neighborhood: "Mission Hill",
    rent: 1150,
    my_side: "sublessor",
    other_name: "Leo",
    other_school: "Drexel University",
    roommates: [],
    landlord: null,
    landlord_company: "Northline Properties",
    agreement: null,
    payments: [],
    outcome_answered: false,
    steps: [],
    created_at: "2026-12-08T09:00:00",
    open: true,
    photos: [],
    ...over,
  } as Match;
}

const OPTIONS = {
  periods: [{ key: "spring_2027", label: "Jan 4 to Jun 26, 2027", start: "2027-01-04", end: "2027-06-26" }],
  household_questions: {
    bedtime: [
      { value: "before_11", label: "before 11" },
      { value: "11_to_1", label: "11 to 1" },
    ],
    smoking_ok: [
      { value: "false", label: "no smoking" },
      { value: "true", label: "smoking OK" },
    ],
    pets_ok: [
      { value: "false", label: "no pets" },
      { value: "true", label: "pets OK" },
    ],
  },
  default_answers: { bedtime: "before_11" },
  room_types: ["private_room", "shared_room", "entire_unit"],
  listing_text_max_chars: 500,
  pass_reasons: [{ value: "other", label: "Other" }],
} as unknown as FormOptions;

const LANDLORDS: LandlordOption[] = [
  { landlord_id: 3, company: "Harbor Gate Rentals", verified: true, persona_key: "harbor_gate" },
  { landlord_id: 4, company: "Northline Properties", verified: true, persona_key: "northline" },
] as LandlordOption[];

const DEMO = {
  listing: {
    maya: {
      neighborhood: "Mission Hill",
      rent: 1150,
      start_date: "2027-01-02",
      end_date: "2027-06-30",
      household: { bedtime: "11_to_1", smoking_ok: false, pets_ok: false },
      roommate_names: ["Priya", "Sam"],
      room_type: "private_room",
      zip_code: "02120",
      beds: 3,
      furnished: true,
      laundry_in_unit: false,
      listing_text: null,
      lease_end: "2027-08-31",
      lease_file_name: "lease_SAMPLE.svg",
    },
  },
  listing_landlord: { maya: "northline" },
  lease_file_name: "lease_SAMPLE.svg",
} as unknown as DemoValues;

describe("S6 listing form helpers (R-TRUST-05, R-PRICE-01)", () => {
  it("puts the lease end on the first Aug 31 on or after the sublet's end", () => {
    expect(leaseEndFor("2027-06-30")).toBe("2027-08-31");
    expect(leaseEndFor("2027-08-31")).toBe("2027-08-31");
    expect(leaseEndFor("2027-12-18")).toBe("2028-08-31");
    expect(leaseEndFor("")).toBe("");
  });

  it("fills Maya's demo values with her landlord and the sample lease, and sends them as typed", () => {
    const base = listingDefaults(OPTIONS, LANDLORDS);
    expect(base.landlord_id).toBe("3");
    expect(base.lease_end).toBe("2027-08-31");
    expect(base.household).toEqual({ bedtime: "before_11", smoking_ok: "false", pets_ok: "false" });
    const filled = demoListing(base, "maya", DEMO, LANDLORDS);
    expect(filled).toMatchObject({ neighborhood: "Mission Hill", rent: "1150", landlord_id: "4", roommates: "Priya, Sam" });
    expect(filled.lease_file_name).toBe("lease_SAMPLE.svg");
    expect(filled.facts.furnished).toBe(true);
    expect(demoListing(base, "nobody", DEMO, LANDLORDS)).toBe(base);
    const sent = listingBody({ ...filled, roommates: " Priya , ,Sam ", listing_text: "  " });
    expect(sent).toMatchObject({
      landlord_id: 4,
      rent: 1150,
      roommate_names: ["Priya", "Sam"],
      household: { bedtime: "11_to_1", smoking_ok: false, pets_ok: false },
      zip_code: "02120",
      beds: 3,
      furnished: true,
      listing_text: null,
      lease_end: "2027-08-31",
      lease_file_name: "lease_SAMPLE.svg",
    });
  });

  it("opens the picked room, else this sublessor's contrast room, else a live one", () => {
    const pending = listing({ id: 1, status: "pending_landlord", is_live: false });
    const live = listing({ id: 2 });
    const a = listing({ id: 3 });
    expect(pickListing([pending, live, a], 1, [3])?.id).toBe(1);
    expect(pickListing([pending, live, a], null, [3])?.id).toBe(3);
    expect(pickListing([pending, live], null, [])?.id).toBe(2);
    expect(pickListing([], null, [])).toBeNull();
  });
});

describe("S6 List your room", () => {
  it("M1 fills the demo values, shows the suggested price as advice, and submits the listing with the lease", async () => {
    let sent: Record<string, unknown> | null = null;
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/demo-values": DEMO,
      "/api/landlords": LANDLORDS,
      "/api/price-suggestion*": { text: "Similar rooms in Mission Hill: median $1,200 (from 14 listings)" },
      "/api/sublessors/9/listings": (_: string, init?: RequestInit) => {
        sent = body(init);
        return { ok: true, message: "Submitted. Waiting for Northline Properties.", next_step: "", data: { listing_id: 5 } };
      },
    });
    const created = vi.fn();
    wrap(<ListingForm userId={9} personaKey="maya" onCreated={created} />);
    await userEvent.click(await screen.findByRole("button", { name: "Fill demo values" }));
    expect(screen.getByRole("textbox", { name: "Neighborhood" })).toHaveValue("Mission Hill");
    expect(await screen.findByText(/Similar rooms in Mission Hill: median \$1,200/)).toBeInTheDocument();
    expect(screen.getByText("Suggested price (advice only, you set the rent):")).toBeInTheDocument();
    expect(screen.getByRole("spinbutton", { name: "Monthly rent ($)" })).toHaveValue(1150); // never replaced by the suggestion
    expect(screen.getByText("lease_SAMPLE.svg")).toBeInTheDocument();
    expect(screen.getByText("Synthetic sample")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Submit listing" }));
    await waitFor(() => expect(created).toHaveBeenCalledWith(5));
    expect(sent).toMatchObject({ neighborhood: "Mission Hill", rent: 1150, landlord_id: 4, lease_end: "2027-08-31", lease_file_name: "lease_SAMPLE.svg" });
  });

  it("RT_TEN_01 a sublet past the lease is refused with the next step, and the form keeps what was typed", async () => {
    fakeApi({
      "/api/form-options": OPTIONS,
      "/api/demo-values": DEMO,
      "/api/landlords": LANDLORDS,
      "/api/price-suggestion*": { text: null },
      "/api/sublessors/9/listings": {
        ok: false,
        message: "Your sublet can't run past your lease (ends Aug 31, 2027).",
        next_step: "Shorten the sublet or update your lease date.",
      },
    });
    const created = vi.fn();
    wrap(<ListingForm userId={9} personaKey={null} onCreated={created} />);
    expect(await screen.findByRole("button", { name: "Fill demo values" })).toBeDisabled(); // no demo values for this persona
    await userEvent.type(screen.getByRole("textbox", { name: "Neighborhood" }), "Fenway");
    await userEvent.click(screen.getByRole("button", { name: "Submit listing" }));
    const refusal = await screen.findByRole("alert");
    expect(refusal).toHaveTextContent("Your sublet can't run past your lease (ends Aug 31, 2027).");
    expect(refusal).toHaveTextContent("Shorten the sublet or update your lease date.");
    expect(created).not.toHaveBeenCalled();
    expect(screen.getByRole("textbox", { name: "Neighborhood" })).toHaveValue("Fenway");
  });
});

describe("S6 status card", () => {
  it("F6 a blocked listing says why, shows the whole chain of trust and Resend sends it again", async () => {
    let resent: Record<string, unknown> | null = null;
    fakeApi({
      "/api/listings/5/resend": (_: string, init?: RequestInit) => {
        resent = body(init);
        return { ok: false, message: "Your landlord still has to verify ownership.", next_step: "Ask Quick Keys Management to verify." };
      },
    });
    wrap(
      <StatusCard
        listing={listing({
          status: "blocked",
          is_live: false,
          headline: "Can't go live: landlord account not verified.",
          next_step: "Your listing goes to them as soon as they verify.",
          can_resend: true,
          landlord_company: "Quick Keys Management",
          landlord_verified: false,
        })}
      />,
    );
    const card = screen.getByRole("article", { name: "Your listing in Mission Hill" });
    expect(within(card).getByText("Can't go live: landlord account not verified.")).toBeInTheDocument();
    expect(within(card).getByText("Blocked")).toBeInTheDocument();
    expect(within(card).getByText("Not verified")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: /Chain of trust/ })).toBeInTheDocument();
    expect(within(card).getByText(/Lease on file · ends Aug 31, 2027/)).toBeInTheDocument();
    expect(within(card).getByText("Synthetic")).toBeInTheDocument();
    await userEvent.click(within(card).getByRole("button", { name: "Resend" }));
    expect(await within(card).findByRole("alert")).toHaveTextContent("Ask Quick Keys Management to verify.");
    expect(resent).toEqual({ sublessor_id: 9 });
  });

  it("a live listing has no Resend; compact, its dates, landlord and lease move under Listing details", () => {
    wrap(<StatusCard listing={listing()} compact />);
    const card = screen.getByRole("article", { name: "Your listing in Mission Hill" });
    expect(card).toHaveClass("status--compact");
    expect(within(card).getByText("Live")).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "Resend" })).toBeNull();
    expect(within(card).getByRole("button", { name: /Chain of trust/ })).toBeInTheDocument();
    expect(within(card).getByText(/Lease on file · ends Aug 31, 2027/).closest("details")).not.toBeNull();
  });
});

describe("S6 audience spotlight (L8, L9)", () => {
  const spot = (over: Record<string, unknown> = {}) => ({
    card: person(42, { first_name: "Quinn", is_audience: true, match_pct: 87 }),
    rank: 3,
    of: 52,
    eligible: true,
    message: "Ranked #3 of 52 for this room",
    household_liked: null,
    ...over,
  });

  it("shows the profile's match %, rank and reasons, and Swipe on this profile hands the card over", async () => {
    fakeApi({ "/api/listings/5/spotlight": spot() });
    const onReview = vi.fn();
    wrap(<Spotlight listingId={5} onReview={onReview} />);
    const region = await screen.findByRole("region", { name: "Audience profile" });
    expect(within(region).getByText("Ranked #3 of 52 for this room")).toBeInTheDocument();
    expect(within(region).getByText("87%")).toBeInTheDocument();
    expect(within(region).getByText("Same bedtime").closest(".chip")).toHaveClass("chip--reason");
    expect(within(region).getByText("Different noise levels (lively vs quiet)").closest(".chip")).toHaveClass("chip--watchout");
    await userEvent.click(within(region).getByRole("button", { name: "Swipe on this profile" }));
    expect(onReview).toHaveBeenCalledWith(expect.objectContaining({ user_id: 42, first_name: "Quinn" }));
  });

  it("after a like or pass it says so instead of offering the swipe", async () => {
    fakeApi({ "/api/listings/5/spotlight": spot({ household_liked: true }) });
    wrap(<Spotlight listingId={5} onReview={vi.fn()} />);
    expect(await screen.findByText("You liked this profile.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Swipe on this profile" })).toBeNull();
  });

  it("draws nothing while no audience profile exists", async () => {
    const fetch = fakeApi({ "/api/listings/5/spotlight": null as unknown as object });
    fetch.mockImplementation(async () => new Response("null", { status: 200, headers: { "Content-Type": "application/json" } }));
    const { container } = wrap(<Spotlight listingId={5} onReview={vi.fn()} />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container.querySelector(".spot")).toBeNull();
  });
});

describe("S6 the subletter card (R-PRIV-01, R-IMG-01)", () => {
  it("shows first name, school, dates, answers, the note and the student step, and nothing private", () => {
    wrap(<PersonCard card={person(1, { note: "Quiet, tidy, on co-op at a biotech.", top_pick: true })} />);
    const card = screen.getByRole("article", { name: "Subletter Sub1" });
    expect(within(card).getByText("Drexel University")).toBeInTheDocument();
    expect(within(card).getByText(/Needs a room Jan 3 to Jun 30, 2027/)).toBeInTheDocument();
    expect(within(card).getByText("Bedtime: 11 to 1")).toBeInTheDocument();
    expect(within(card).getByText("Note with their like: “Quiet, tidy, on co-op at a biotech.”")).toBeInTheDocument();
    expect(within(card).getByText("Top pick today")).toBeInTheDocument();
    expect(within(card).getByText("Synthetic")).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: /Chain of trust/ })).toBeInTheDocument();
    expect(within(card).queryByRole("img")).toBeNull(); // initials art, never a photo
    expect(card.textContent).not.toMatch(/@|budget|work area|commute/i);
  });
});

describe("S6 Likes you (L10, F9)", () => {
  it("lists who liked the room with Review, and shows the empty state otherwise", async () => {
    let likes = [person(1, { first_name: "Jordan", note: "Hi!" }), person(2, { first_name: "Quinn", is_audience: true })];
    fakeApi({ "/api/listings/5/likes": () => likes });
    const onReview = vi.fn();
    const view = wrap(<LikesYou listingId={5} onReview={onReview} />);
    const list = await screen.findByRole("list", { name: "Subletters who liked your room" });
    expect(within(list).getByText("“Hi!”")).toBeInTheDocument();
    expect(within(list).getAllByText("Synthetic")).toHaveLength(2); // R-DATA-02 on every person
    expect(within(list).getByText("Audience profile")).toBeInTheDocument();
    await userEvent.click(within(list).getByRole("button", { name: "Review Jordan" }));
    expect(onReview).toHaveBeenCalledWith(expect.objectContaining({ first_name: "Jordan" }));
    view.unmount();
    likes = [];
    wrap(<LikesYou listingId={5} onReview={onReview} />);
    expect(await screen.findByRole("heading", { name: "No likes yet" })).toBeInTheDocument();
  });
});

describe("S6 held review (L10, F9)", () => {
  function renderReview(onMatch = vi.fn(), onDone = vi.fn()) {
    wrap(
      <ReviewPanel
        reviewing={{ card: person(42, { first_name: "Quinn" }), from: "spotlight" }}
        listingId={5}
        sublessorId={9}
        place="Mission Hill"
        reasons={[{ value: "other", label: "Other" }]}
        onDone={onDone}
        onMatch={onMatch}
      />,
    );
    return { onMatch, onDone };
  }

  it("L10 a like that completes a mutual like makes the match and holds back this window's toast", async () => {
    let sent: Record<string, unknown> | null = null;
    fakeApi({
      "/api/listings/5/swipes": (_: string, init?: RequestInit) => {
        sent = body(init);
        return ok("It's a match!", { matched: true, match_id: 77 });
      },
    });
    const { onMatch, onDone } = renderReview();
    await userEvent.click(within(screen.getByRole("region", { name: "Reviewing Quinn" })).getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(onMatch).toHaveBeenCalledWith({ matchId: 77, other: "Quinn", place: "Mission Hill" }));
    expect(onDone).toHaveBeenCalled();
    expect(sent).toEqual({ sublessor_id: 9, subletter_id: 42, liked: true, pass_reason: null });
    expect(isHeldBack(MATCH_KIND)).toBe(true);
  });

  it("a recorded swipe drops the profile from the cached deck and Likes you and marks the spotlight at once", async () => {
    fakeApi({ "/api/listings/5/swipes": ok("Liked.", { matched: false }) });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
    const quinn = person(42, { first_name: "Quinn" });
    client.setQueryData(["spotlight", 5], { card: quinn, rank: 1, of: 2, eligible: true, message: "Ranked #1 of 2", household_liked: null });
    client.setQueryData(["household-deck", 5], householdDeck([quinn, person(2)]));
    client.setQueryData(["listing-likes", 5], [quinn]);
    // Hold the refetches back, so what the window shows next is the cache this panel wrote.
    const invalidate = vi.spyOn(client, "invalidateQueries").mockResolvedValue();
    const onDone = vi.fn();
    render(
      <QueryClientProvider client={client}>
        <MotionConfig reducedMotion="always">
          <ToastProvider>
            <ReviewPanel
              reviewing={{ card: quinn, from: "spotlight" }}
              listingId={5}
              sublessorId={9}
              place="Mission Hill"
              reasons={[]}
              onDone={onDone}
              onMatch={vi.fn()}
            />
          </ToastProvider>
        </MotionConfig>
      </QueryClientProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(client.getQueryData<{ household_liked: boolean | null }>(["spotlight", 5])?.household_liked).toBe(true);
    expect(client.getQueryData<Deck>(["household-deck", 5])?.cards.map((c) => c.user_id)).toEqual([2]);
    expect(client.getQueryData<SubletterCard[]>(["listing-likes", 5])).toEqual([]);
    invalidate.mockRestore();
  });

  it("F9 a pass makes no match; a refusal keeps the card and says what to do", async () => {
    const sent: Record<string, unknown>[] = [];
    let refuse = true;
    fakeApi({
      "/api/listings/5/swipes": (_: string, init?: RequestInit) => {
        sent.push(body(init));
        return refuse ? { ok: false, message: "You already swiped on this profile.", next_step: "Pick another profile." } : ok("Passed.");
      },
    });
    const { onMatch, onDone } = renderReview();
    const region = screen.getByRole("region", { name: "Reviewing Quinn" });
    await userEvent.click(within(region).getByRole("button", { name: "✕ Pass" }));
    await userEvent.click(within(region).getByRole("button", { name: "Other" }));
    expect(await within(region).findByRole("alert")).toHaveTextContent("Pick another profile.");
    expect(onDone).not.toHaveBeenCalled();
    refuse = false;
    await userEvent.click(within(region).getByRole("button", { name: "✕ Pass" }));
    await userEvent.click(within(region).getByRole("button", { name: "✕ Pass" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(sent.map((s) => s.pass_reason)).toEqual(["other", null]);
    expect(onMatch).not.toHaveBeenCalled();
    expect(isHeldBack(MATCH_KIND)).toBe(false);
  });
});

function householdDeck(cards: SubletterCard[]): Deck {
  return {
    mode: "hybrid",
    mode_label: "Ranked by: hybrid model",
    n_swipes: 0,
    cf_weight: 0,
    top_pick_id: null,
    top_pick_is_new: false,
    empty_message: cards.length ? null : "No subletters fit your room's dates right now.",
    next_steps: [],
    failed_checks: {},
    cards,
  } as unknown as Deck;
}

describe("S6 Swipe subletters", () => {
  it("swipes the household's deck by buttons and keys, with Up next, and empties out", async () => {
    let cards = [person(1, { top_pick: true }), person(2), person(3)];
    const sent: Record<string, unknown>[] = [];
    fakeApi({
      "/api/listings/5/deck": () => householdDeck(cards),
      "/api/listings/5/swipes": (_: string, init?: RequestInit) => {
        const b = body(init);
        sent.push(b);
        cards = cards.filter((c) => c.user_id !== b.subletter_id);
        return ok("ok", { matched: false });
      },
    });
    wrap(<SubletterDeck listingId={5} sublessorId={9} place="Mission Hill" reasons={[{ value: "other", label: "Other" }]} onMatch={vi.fn()} />);
    const card = await screen.findByTestId("swipe-card");
    expect(card).toHaveAttribute("data-user-id", "1");
    expect(screen.getByText("Ranked by: hybrid model · 3 subletters in your deck")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Up next" })).getByText("Sub2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(screen.getByTestId("swipe-card")).toHaveAttribute("data-user-id", "2"));
    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    await waitFor(() => expect(screen.getByTestId("swipe-card")).toHaveAttribute("data-user-id", "3"));
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(await screen.findByRole("heading", { name: "No subletters to swipe right now" })).toBeInTheDocument();
    expect(sent.map((s) => [s.subletter_id, s.liked])).toEqual([
      [1, true],
      [2, false],
      [3, true],
    ]);
  });

  it("a match from the deck reports it; paused, the keys leave the deck alone", async () => {
    const onMatch = vi.fn();
    const sent: unknown[] = [];
    fakeApi({
      "/api/listings/5/deck": householdDeck([person(1)]),
      "/api/listings/5/swipes": (_: string, init?: RequestInit) => {
        sent.push(body(init));
        return ok("It's a match!", { matched: true, match_id: 8 });
      },
    });
    const view = wrap(<SubletterDeck listingId={5} sublessorId={9} place="Mission Hill" reasons={[]} onMatch={onMatch} paused />);
    await screen.findByTestId("swipe-card");
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    await act(async () => {
      await Promise.resolve();
    });
    expect(sent).toHaveLength(0);
    view.unmount();
    wrap(<SubletterDeck listingId={5} sublessorId={9} place="Mission Hill" reasons={[]} onMatch={onMatch} />);
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    await waitFor(() => expect(onMatch).toHaveBeenCalledWith({ matchId: 8, other: "Sub1", place: "Mission Hill" }));
  });

  it("a refused swipe brings the card back with the refusal", async () => {
    fakeApi({
      "/api/listings/5/deck": householdDeck([person(1), person(2)]),
      "/api/listings/5/swipes": { ok: false, message: "Your room isn't live.", next_step: "Wait for your landlord's approval." },
    });
    wrap(<SubletterDeck listingId={5} sublessorId={9} place="Mission Hill" reasons={[]} onMatch={vi.fn()} />);
    await screen.findByTestId("swipe-card");
    await userEvent.click(screen.getByRole("button", { name: "♥ Like" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wait for your landlord's approval.");
    expect(screen.getByTestId("swipe-card")).toHaveAttribute("data-user-id", "1");
  });
});

describe("S6 the deal from the sublessor's side (L11, F7, F8, M1)", () => {
  const routes = (calls: string[], answer: (path: string) => object = () => ok("Done.")) => ({
    "/api/listings/5": listing(),
    "/api/matches/*": (path: string) => {
      calls.push(path);
      return answer(path);
    },
    "/api/roommate-approvals/*": (path: string, init?: RequestInit) => {
      calls.push(`${path} ${JSON.stringify(body(init))}`);
      return answer(path);
    },
  });

  it("L11 Propose sublet, then one Approve / Reject per roommate; F7's Reject records the roommate's no", async () => {
    const calls: string[] = [];
    fakeApi(routes(calls));
    const view = wrap(<DealCard match={match()} userId={9} reminderHours={48} timeoutHours={72} />);
    const deal = screen.getByRole("article", { name: "Deal with Leo, Mission Hill" });
    expect(within(deal).queryByRole("button", { name: "Pay first month + deposit (simulated)" })).toBeNull();
    await userEvent.click(within(deal).getByRole("button", { name: "Propose sublet" }));
    await waitFor(() => expect(calls).toEqual(["/api/matches/11/propose"]));
    view.unmount();
    const proposed = match({
      status: "proposed",
      status_label: "Proposed",
      roommates: [
        { id: 31, name: "Priya", decision: "approved", reason: null },
        { id: 32, name: "Sam", decision: "pending", reason: null },
      ] as Match["roommates"],
    });
    wrap(<DealCard match={proposed} userId={9} reminderHours={48} timeoutHours={72} />);
    expect(screen.getByText("Priya: approved")).toBeInTheDocument();
    expect(screen.getByText("Sam: waiting")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve Priya" })).toBeNull(); // already answered
    await userEvent.click(screen.getByRole("button", { name: "Reject Sam" }));
    await waitFor(() => expect(calls[1]).toBe(`/api/roommate-approvals/32 ${JSON.stringify({ approve: false, reason: ROOMMATE_DECLINED })}`));
  });

  it("F8 a proposal on a held room shows the refusal with its next step", async () => {
    const calls: string[] = [];
    fakeApi(routes(calls, () => ({ ok: false, message: "This room is on hold for another subletter.", next_step: "It's reserved until that deal completes or is cancelled." })));
    wrap(<DealCard match={match({ other_name: "Jordan" })} userId={9} reminderHours={48} timeoutHours={72} />);
    await userEvent.click(screen.getByRole("button", { name: "Propose sublet" }));
    const refusal = await screen.findByRole("alert");
    expect(refusal).toHaveTextContent("This room is on hold for another subletter.");
    expect(refusal).toHaveTextContent("It's reserved until that deal completes or is cancelled.");
  });

  it("M1 the sublessor signs, waits for the landlord and payment, checks the room and answers the outcome", async () => {
    const calls: string[] = [];
    fakeApi(routes(calls));
    const agreement = {
      rent: 1150,
      deposit: 1150,
      fee: 49,
      start_date: "2027-01-02",
      end_date: "2027-06-30",
      signed_by_sublessor: false,
      signed_by_subletter: false,
      address: null,
      fully_signed: false,
    };
    const pending = wrap(<DealCard match={match({ status: "landlord_pending", status_label: "Waiting for the landlord" })} userId={9} reminderHours={48} timeoutHours={72} />);
    expect(screen.getByText(/Waiting for Northline Properties to approve Leo for your room/)).toBeInTheDocument();
    pending.unmount();
    const approved = wrap(<DealCard match={match({ status: "landlord_approved", agreement })} userId={9} reminderHours={48} timeoutHours={72} />);
    expect(screen.queryByText("Address (fictional)")).toBeNull(); // R-PRIV-01: only once both have signed
    expect(screen.getByText("$49")).toBeInTheDocument(); // the sublessor's fee
    await userEvent.click(screen.getByRole("button", { name: "Sign" }));
    await waitFor(() => expect(calls).toContain("/api/matches/11/sign"));
    approved.unmount();
    const signed = { ...agreement, signed_by_sublessor: true, signed_by_subletter: true, fully_signed: true, address: "12 Elm Row, Unit 3, Boston" };
    const moved = wrap(
      <DealCard
        match={match({ status: "moved_in", agreement: signed, payments: [{ kind: "deposit", amount: 1150, status: "held" }] as Match["payments"] })}
        userId={9}
        reminderHours={48}
        timeoutHours={72}
      />,
    );
    expect(screen.getByText("Address (fictional)")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm move-in" })).toBeNull(); // the subletter's step
    await userEvent.click(screen.getByRole("button", { name: "Room checked" }));
    await waitFor(() => expect(calls).toContain("/api/matches/11/room-checked"));
    await userEvent.click(within(screen.getByRole("group", { name: "Did it work out?" })).getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(calls).toContain("/api/matches/11/outcome"));
    moved.unmount();
  });
});

describe("S6 match news (root step 7 decision 4)", () => {
  it("a match made in the other window gets a banner; one made here never does", () => {
    const first = [match({ id: 1 })];
    const { result, rerender } = renderHook(({ list }: { list: Match[] }) => useMatchNews(list), { initialProps: { list: first } });
    expect(result.current.banner).toBeNull(); // matches seen on first load are old news
    act(() => result.current.onMatch({ matchId: 2, other: "Leo", place: "Mission Hill" }));
    rerender({ list: [...first, match({ id: 2 })] });
    expect(result.current.news?.matchId).toBe(2);
    expect(result.current.banner).toBeNull();
    rerender({ list: [...first, match({ id: 2 }), match({ id: 3, other_name: "Quinn", neighborhood: "Fenway" })] });
    expect(result.current.banner).toEqual({ matchId: 3, other: "Quinn", place: "Fenway" });
    act(() => result.current.closeBanner());
    expect(result.current.banner).toBeNull();
  });
});
