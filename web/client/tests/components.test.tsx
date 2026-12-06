import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MotionConfig, MotionGlobalConfig } from "framer-motion";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Photo, TrustChain as Chain } from "../src/api/client";
import { Avatar, initialsOf } from "../src/design/Avatar";
import { Badge, RealFactsBadge, SimulatedBadge, StatusBadge, statusTone, SyntheticBadge, UnverifiedExternalBadge } from "../src/design/Badge";
import { Button } from "../src/design/Button";
import { Card } from "../src/design/Card";
import { Chip } from "../src/design/Chip";
import { EmptyState } from "../src/design/EmptyState";
import { PhotoGallery, TAP_SLOP_PX } from "../src/design/PhotoGallery";
import { Refusal } from "../src/design/Refusal";
import { RoomArt } from "../src/design/RoomArt";
import { Tabs } from "../src/design/Tabs";
import { Timeline } from "../src/design/Timeline";
import { TOAST_MS, ToastProvider, useToast } from "../src/design/Toast";
import { TrustChain } from "../src/design/TrustChain";
import { setParams } from "../src/session/url";

afterEach(() => {
  window.history.replaceState(null, "", "/");
  vi.useRealTimers();
});

const PHOTOS: Photo[] = [
  { src: "/api/photos/bedroom/a.jpg", kind: "bedroom", label: "Illustrative photo · not this room", credit_id: "a" },
  { src: "/api/photos/common/b.jpg", kind: "common", label: "Illustrative photo · not this room", credit_id: "b" },
  { src: "/api/photos/neighborhood/c.jpg", kind: "neighborhood", label: "Illustrative photo of Allston", credit_id: "c" },
];

const CHAIN: Chain = {
  caption: "In production: deed or management agreement, matched against city property records. Simulated here, offline.",
  passed: false,
  steps: [
    { key: "owner", label: "Owner verified", status: "pass", detail: "Deed on file, matched to the city record." },
    { key: "tenant", label: "Tenant confirmed by owner", status: "pending", detail: "Waiting for the landlord's approval." },
    { key: "student", label: "Student verified", status: "fail", detail: "School email check failed." },
  ],
};

describe("S4 Button", () => {
  it("renders each variant as a pill button and the large swipe size", () => {
    render(
      <>
        <Button>Like</Button>
        <Button variant="danger">Reject</Button>
        <Button size="lg" variant="secondary">
          Pass
        </Button>
      </>,
    );
    expect(screen.getByRole("button", { name: "Like" })).toHaveClass("btn", "btn--primary", "btn--md");
    expect(screen.getByRole("button", { name: "Reject" })).toHaveClass("btn--danger");
    expect(screen.getByRole("button", { name: "Pass" })).toHaveClass("btn--lg");
    expect(screen.getByRole("button", { name: "Like" })).toHaveAttribute("type", "button");
  });

  it("is disabled and marked busy while a request runs", async () => {
    const onClick = vi.fn();
    render(
      <Button busy onClick={onClick}>
        Sign
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Sign" });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(button.querySelector(".btn__spinner")).not.toBeNull();
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("S4 Badge (R-DATA-02, R-AGG-01, root section 10)", () => {
  it("labels synthetic users and listings, and listings from a real room", () => {
    render(
      <>
        <SyntheticBadge />
        <SyntheticBadge source="scraped" />
        <SimulatedBadge />
        <UnverifiedExternalBadge />
        <RealFactsBadge />
      </>,
    );
    expect(screen.getByText("Synthetic")).toBeInTheDocument();
    expect(screen.getByText("Synthetic · real room facts")).toBeInTheDocument();
    expect(screen.getByText("Simulated check")).toBeInTheDocument();
    expect(screen.getByText("Unverified · not on Roomr").closest(".badge")).toHaveClass("badge--amber");
    expect(screen.getByText("Real listing · room facts only")).toBeInTheDocument();
  });

  it("colors statuses the same way in every window, as the Streamlit backup does (review round 2)", () => {
    expect(statusTone("live")).toBe("sage");
    expect(statusTone("on_hold")).toBe("sage");
    expect(statusTone("matched")).toBe("sage");
    expect(statusTone("verified")).toBe("sage");
    expect(statusTone("pending_landlord")).toBe("amber");
    expect(statusTone("landlord_no_response")).toBe("amber");
    expect(statusTone("roommates_approved")).toBe("amber");
    expect(statusTone("held")).toBe("sage"); // money held on the platform is the good state after paying (round 4)
    expect(statusTone("blocked")).toBe("brick");
    expect(statusTone("cancelled")).toBe("brick");
    expect(statusTone("something_new")).toBe("neutral");
    render(<StatusBadge status="blocked" />);
    expect(screen.getByText("blocked").closest(".badge")).toHaveClass("badge--brick");
  });

  it("takes a tone and an icon", () => {
    render(
      <Badge tone="sky" icon={<svg data-testid="icon" />}>
        Info
      </Badge>,
    );
    expect(screen.getByText("Info")).toHaveClass("badge--sky");
    expect(screen.getByTestId("icon").parentElement).toHaveAttribute("aria-hidden", "true");
  });
});

describe("S4 Chip", () => {
  it("colors reasons sage, watch-outs amber, flags brick and the CF reason sky, large on cards", () => {
    render(
      <>
        <Chip kind="reason" size="lg">
          Covers your dates
        </Chip>
        <Chip kind="watchout">Near the top of your budget</Chip>
        <Chip kind="flag">Possible scam</Chip>
        <Chip kind="cf">Because you liked the room in Brighton</Chip>
      </>,
    );
    expect(screen.getByText("Covers your dates").parentElement).toHaveClass("chip--reason", "chip--lg");
    expect(screen.getByText("Near the top of your budget").parentElement).toHaveClass("chip--watchout");
    expect(screen.getByText("Possible scam").parentElement).toHaveClass("chip--flag");
    expect(screen.getByText("Because you liked the room in Brighton").parentElement).toHaveClass("chip--cf");
  });

  it("a likeable detail chip is a toggle button", async () => {
    const onToggle = vi.fn();
    render(
      <Chip onToggle={onToggle} pressed={false}>
        In-unit laundry
      </Chip>,
    );
    const chip = screen.getByRole("button", { name: "In-unit laundry" });
    expect(chip).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(chip);
    expect(onToggle).toHaveBeenCalledOnce();
  });
});

describe("S4 Card, Refusal and EmptyState", () => {
  it("Card renders its element with the highlight ring", () => {
    render(
      <Card as="article" highlight aria-label="Top pick">
        Room
      </Card>,
    );
    expect(screen.getByRole("article", { name: "Top pick" })).toHaveClass("card", "card--highlight");
  });

  it("Refusal says what happened and what to do next (R-UX-01)", async () => {
    const onDismiss = vi.fn();
    render(<Refusal message="This room is on hold." nextStep="Keep swiping." onDismiss={onDismiss} />);
    const alert = screen.getByRole("alert");
    expect(within(alert).getByText("This room is on hold.")).toBeInTheDocument();
    expect(within(alert).getByText("Keep swiping.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(onDismiss).toHaveBeenCalledOnce();
  });

  it("EmptyState shows a title, its text and actions", () => {
    render(
      <EmptyState title="No rooms match yet" actions={<button type="button">Join waitlist</button>}>
        <p>Widen your budget.</p>
      </EmptyState>,
    );
    expect(screen.getByRole("heading", { name: "No rooms match yet" })).toBeInTheDocument();
    expect(screen.getByText("Widen your budget.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Join waitlist" })).toBeInTheDocument();
  });
});

describe("S4 Avatar and RoomArt (people never get photos, R-IMG-01)", () => {
  it("draws initials, the same color for the same name", () => {
    expect(initialsOf("Leo")).toBe("LE");
    expect(initialsOf("Nadia · Northline Properties")).toBe("NN");
    expect(initialsOf("Mary Ann")).toBe("MA");
    const { container } = render(
      <>
        <Avatar name="Leo" />
        <Avatar name="Leo" labelled />
      </>,
    );
    const [a, b] = container.querySelectorAll(".avatar");
    expect(a?.getAttribute("style")).toBe(b?.getAttribute("style"));
    expect(screen.getByRole("img", { name: "Leo" })).toHaveTextContent("LE");
    expect(container.querySelector("img")).toBeNull();
  });

  it("RoomArt names the neighborhood and is hidden when it only sits under a photo", () => {
    const { rerender } = render(<RoomArt neighborhood="Mission Hill" />);
    expect(screen.getByRole("img", { name: "No photo: a room in Mission Hill" })).toHaveTextContent("Mission Hill");
    rerender(<RoomArt neighborhood="Mission Hill" decorative />);
    expect(screen.queryByRole("img")).toBeNull();
  });
});

describe("S4 PhotoGallery (web 3.4, R-IMG-01)", () => {
  it("labels every photo as illustrative, links its credit and keeps RoomArt underneath", () => {
    const { container } = render(<PhotoGallery photos={PHOTOS} neighborhood="Allston" />);
    const img = screen.getByRole("img", { name: "Illustrative photo · not this room" });
    expect(img).toHaveAttribute("src", "/api/photos/bedroom/a.jpg");
    expect(img).toHaveAttribute("loading", "lazy");
    expect(screen.getByText("Illustrative photo · not this room", { selector: ".gallery__label" })).toBeVisible();
    const credit = screen.getByRole("link", { name: "Photo credit (opens in a new tab)" });
    expect(credit).toHaveAttribute("href", "/?page=credits#credit-a");
    expect(credit).toHaveAttribute("target", "_blank"); // a swipe card keeps its state (review round 5)
    expect(container.querySelector(".room-art")).toHaveAttribute("aria-hidden", "true");
  });

  it("a tap on the right or left half moves between photos; a drag does not", () => {
    render(<PhotoGallery photos={PHOTOS} neighborhood="Allston" />);
    const next = screen.getByRole("button", { name: "Next photo" });
    // A mouse click has detail >= 1; a keyboard Enter or Space has detail 0.
    fireEvent.pointerDown(next, { clientX: 100, clientY: 100 });
    fireEvent.click(next, { clientX: 100 + TAP_SLOP_PX - 3, clientY: 100, detail: 1 });
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/common/b.jpg");
    fireEvent.pointerDown(next, { clientX: 100, clientY: 100 });
    fireEvent.click(next, { clientX: 100 + TAP_SLOP_PX + 20, clientY: 100, detail: 1 });
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/common/b.jpg");
    // A press that became a drag and ended elsewhere never swallows the next keyboard press (review round 3).
    fireEvent.pointerDown(next, { clientX: 300, clientY: 100 });
    fireEvent.click(next, { clientX: 0, clientY: 0, detail: 0 });
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/neighborhood/c.jpg");
    fireEvent.click(screen.getByRole("button", { name: "Previous photo" }));
    fireEvent.click(screen.getByRole("button", { name: "Previous photo" }));
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/bedroom/a.jpg");
    fireEvent.click(screen.getByRole("button", { name: "Previous photo" }));
    expect(screen.getByRole("img", { name: "Illustrative photo of Allston" })).toBeInTheDocument();
  });

  it("skips a photo that fails to load and still moves between the others (review round 1)", () => {
    render(<PhotoGallery photos={PHOTOS} neighborhood="Allston" />);
    fireEvent.error(screen.getByRole("img"));
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/common/b.jpg");
    fireEvent.click(screen.getByRole("button", { name: "Next photo" }));
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/neighborhood/c.jpg");
    fireEvent.click(screen.getByRole("button", { name: "Next photo" }));
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/common/b.jpg");
  });

  it("keeps its credit link on the window's current URL", () => {
    window.history.replaceState(null, "", "/?role=subletter&as=user:4");
    render(<PhotoGallery photos={PHOTOS} neighborhood="Allston" />);
    const credit = () => screen.getByRole("link", { name: "Photo credit (opens in a new tab)" });
    expect(credit()).toHaveAttribute("href", "/?role=subletter&as=user%3A4&page=credits#credit-a");
    act(() => setParams({ as: "user:9" }));
    expect(credit()).toHaveAttribute("href", "/?role=subletter&as=user%3A9&page=credits#credit-a");
  });

  it("opens on the start photo, and on the new start when the room changes", () => {
    const { rerender } = render(<PhotoGallery photos={PHOTOS} neighborhood="Allston" start={1} />);
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/common/b.jpg");
    rerender(<PhotoGallery photos={PHOTOS.slice(0, 2).reverse()} neighborhood="Fenway" start={0} />);
    expect(screen.getByRole("img")).toHaveAttribute("src", "/api/photos/common/b.jpg");
  });

  it("falls back to RoomArt when a photo fails to load, or when there is none", () => {
    const { rerender } = render(<PhotoGallery photos={PHOTOS.slice(0, 1)} neighborhood="Allston" />);
    fireEvent.error(screen.getByRole("img", { name: "Illustrative photo · not this room" }));
    expect(screen.getByRole("img", { name: "No photo: a room in Allston" })).toBeInTheDocument();
    rerender(<PhotoGallery photos={[]} neighborhood="Fenway" />);
    expect(screen.getByRole("img", { name: "No photo: a room in Fenway" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Next photo" })).toBeNull();
  });
});

function ToastButton() {
  const { push } = useToast();
  return (
    <button type="button" onClick={() => push({ title: "Northline approved your listing", kind: "notification" })}>
      Notify
    </button>
  );
}

describe("S4 Toast", () => {
  it("stacks toasts top-right in a polite live region and dismisses them after 5 s", async () => {
    vi.useFakeTimers();
    render(
      <ToastProvider>
        <ToastButton />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Notify" }));
    const region = screen.getByRole("status", { name: "Notifications" });
    expect(region).toHaveAttribute("aria-live", "polite");
    expect(within(region).getByText("Northline approved your listing")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(TOAST_MS - 100));
    expect(within(region).getByText("Northline approved your listing")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(200));
    vi.useRealTimers(); // the exit animation finishes on a real frame
    await waitFor(() => expect(within(region).queryByText("Northline approved your listing")).toBeNull());
  });

  it("closes on its button", async () => {
    render(
      <ToastProvider>
        <ToastButton />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Notify" }));
    await userEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));
    await vi.waitFor(() => expect(screen.queryByText("Northline approved your listing")).toBeNull());
  });
});

describe("S4 TrustChain (web 3.2)", () => {
  it("shows each step's state and opens a popover with the details and the Simulated check caption", async () => {
    const { container } = render(<TrustChain chain={CHAIN} />);
    const chain = screen.getByRole("button", { name: /Chain of trust\. Owner verified: passed; Tenant confirmed by owner: not yet; Student verified: failed/ });
    expect(container.querySelector(".trust__step--pass")).toHaveTextContent("Owner verified");
    // The arrow ends a step, so a wrapped line never starts with one (visual review round 2).
    expect(container.querySelectorAll(".trust__link")[0]?.lastElementChild).toHaveClass("trust__arrow");
    expect(container.querySelectorAll(".trust__link")[2]?.querySelector(".trust__arrow")).toBeNull();
    expect(container.querySelector(".trust__step--pending")).toHaveTextContent("Tenant confirmed by owner");
    expect(container.querySelector(".trust__step--fail")).toHaveTextContent("Student verified");
    await userEvent.click(chain);
    const panel = screen.getByRole("dialog", { name: "Chain of trust" });
    expect(within(panel).getByText("School email check failed.")).toBeInTheDocument();
    expect(within(panel).getByText("Simulated check")).toBeInTheDocument();
    expect(within(panel).getByText(CHAIN.caption)).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await userEvent.click(chain);
    expect(within(screen.getByRole("dialog", { name: "Chain of trust" })).getByRole("heading", { name: "Chain of trust" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("says on the chain itself which steps haven't passed, with the failed reason under it (review round 1)", () => {
    render(<TrustChain chain={CHAIN} />);
    expect(screen.getByText("· not yet")).toBeInTheDocument();
    expect(screen.getByText("· failed")).toBeInTheDocument();
    expect(screen.getByText("School email check failed.", { selector: ".trust__reason" })).toBeVisible();
    expect(screen.queryByText("Deed on file, matched to the city record.")).toBeNull(); // a pass's detail stays in the popover
  });

  it("moves focus into the popover and back to the chain on Escape", async () => {
    render(<TrustChain chain={CHAIN} />);
    const chain = screen.getByRole("button", { name: /Chain of trust/ });
    await userEvent.click(chain);
    expect(screen.getByRole("dialog", { name: "Chain of trust" })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(chain).toHaveFocus();
  });

  it("shows only the steps it is given (a room card: owner and tenant)", () => {
    render(<TrustChain chain={{ ...CHAIN, steps: CHAIN.steps.slice(0, 2) }} />);
    expect(screen.queryByText("Student verified")).toBeNull();
  });

  it("pulses a step that passes while shown", () => {
    const { container, rerender } = render(<TrustChain chain={CHAIN} />);
    expect(container.querySelector(".trust__step--pulse")).toBeNull();
    const passed = { ...CHAIN, steps: CHAIN.steps.map((s) => (s.key === "tenant" ? { ...s, status: "pass" as const } : s)) };
    rerender(<TrustChain chain={passed} />);
    expect(container.querySelector(".trust__step--pulse")).toHaveTextContent("Tenant confirmed by owner");
  });

  it("lights the steps up from dim without reduced motion, and shows them at once with it", () => {
    MotionGlobalConfig.skipAnimations = false;
    try {
      const first = render(
        <MotionConfig reducedMotion="never">
          <TrustChain chain={CHAIN} />
        </MotionConfig>,
      );
      const dim = first.container.querySelector<HTMLElement>(".trust__step");
      expect(Number(dim?.style.opacity)).toBeLessThan(1);
      first.unmount();
      const second = render(
        <MotionConfig reducedMotion="always">
          <TrustChain chain={CHAIN} />
        </MotionConfig>,
      );
      const step = second.container.querySelector<HTMLElement>(".trust__step");
      expect(step?.style.opacity === "" || Number(step?.style.opacity) === 1).toBe(true);
    } finally {
      MotionGlobalConfig.skipAnimations = true;
    }
  });
});

describe("S4 Timeline", () => {
  it("marks done, current and to-do steps, with times on done steps and a cancel reason", () => {
    render(
      <Timeline
        steps={[
          { label: "Matched", state: "done", at: "2026-12-08T09:00:00" },
          { label: "Proposed", state: "current", at: null },
          { label: "Signed", state: "todo", at: null },
        ]}
        cancelText="A roommate said no."
      />,
    );
    const list = screen.getByRole("list", { name: "Deal status" });
    const items = within(list).getAllByRole("listitem");
    expect(items[0]).toHaveClass("timeline__step--done");
    expect(items[0]).toHaveTextContent("Tue, Dec 8, 9:00 AM");
    expect(items[1]).toHaveAttribute("aria-current", "step");
    expect(items[2]).toHaveClass("timeline__step--todo");
    expect(items[3]).toHaveTextContent("Cancelled: A roommate said no.");
  });
});

describe("S4 Tabs (keyed: the open tab survives refreshes and reloads)", () => {
  const TABS = [
    { key: "swipe", label: "Swipe" },
    { key: "likes", label: "Likes you", count: 2 },
    { key: "matches", label: "Matches" },
  ];

  it("keeps the open tab in the URL and moves with the arrow keys", async () => {
    const { unmount } = render(
      <Tabs tabs={TABS} label="Subletter">
        {(active) => <p>Panel {active}</p>}
      </Tabs>,
    );
    expect(screen.getByText("Panel swipe")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Likes you 2" }));
    expect(screen.getByText("Panel likes")).toBeInTheDocument();
    expect(new URLSearchParams(window.location.search).get("tab")).toBe("likes");
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Matches" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Matches" })).toHaveFocus();
    unmount();
    render(
      <Tabs tabs={TABS} label="Subletter">
        {(active) => <p>Panel {active}</p>}
      </Tabs>,
    );
    expect(screen.getByText("Panel matches")).toBeInTheDocument();
  });

  it("ignores an unknown tab in the URL", () => {
    window.history.replaceState(null, "", "/?tab=nope");
    render(
      <Tabs tabs={TABS} label="Subletter">
        {(active) => <p>Panel {active}</p>}
      </Tabs>,
    );
    expect(screen.getByRole("tab", { name: "Swipe" })).toHaveAttribute("aria-selected", "true");
  });
});
