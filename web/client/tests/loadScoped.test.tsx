import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LiveProvider } from "../src/api/LiveProvider";
import type { Change, LiveDeps } from "../src/api/live";
import { ToastProvider, useToast } from "../src/design/Toast";
import { MATCH_PARAM } from "../src/features/deals/Matches";
import { LOAD_SCOPED_PARAMS } from "../src/session/url";
import { LISTING_PARAM } from "../src/windows/Sublessor/SublessorWindow";

function change(event_id: number): Change {
  return { generation: "g1", scenario: "LIVE", event_id, reset: false, initial: false, events: [] };
}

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
    fetchSignature: async () => ({ ...change(1), initial: true }),
  };
  return { deps, emit: (c: Change) => act(() => listener?.({ data: JSON.stringify(c) } as MessageEvent<string>)) };
}

function Reader() {
  const q = useQuery({ queryKey: ["deck"], queryFn: async () => 1 });
  return <p>{`deck:${q.data ?? "-"}`}</p>;
}

const sleep = (ms: number) => act(() => new Promise((r) => setTimeout(r, ms)));

// S10: a scenario load starts a new story and reuses ids, so the window drops the previous preset's
// open tab, match and room from its URL (F10's "No rooms match yet" is on the first tab); a change
// within the load keeps them, and the role, zoom and page are never the load's.
describe("S10 a scenario load drops the load-scoped URL parameters", () => {
  it("lists the window's match and room parameters", () => {
    expect(LOAD_SCOPED_PARAMS).toContain(MATCH_PARAM);
    expect(LOAD_SCOPED_PARAMS).toContain(LISTING_PARAM);
    expect(LOAD_SCOPED_PARAMS).toContain("tab");
  });

  it("drops tab, match and listing on a load, and keeps them on an ordinary change", async () => {
    window.history.replaceState(null, "", "/?role=sublessor&tab=matches&match=7&listing=3&zoom=1");
    const live = fakeLive();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <LiveProvider deps={live.deps}>
          <Reader />
        </LiveProvider>
      </QueryClientProvider>,
    );
    await sleep(50);
    live.emit(change(2)); // another window acted: same load
    await sleep(20);
    expect(new URLSearchParams(window.location.search).get("tab")).toBe("matches");
    expect(new URLSearchParams(window.location.search).get("match")).toBe("7");
    live.emit({ ...change(3), generation: "g2", scenario: null, reset: true }); // a load erased the database
    await waitFor(() => expect(window.location.search).toBe("?role=sublessor&zoom=1"));
    window.history.replaceState(null, "", "/?role=sublessor&tab=matches");
    live.emit({ ...change(4), generation: "g2", scenario: "F10_NO_MATCHES", reset: true }); // the same load, recorded
    await sleep(20);
    expect(window.location.search).toBe("?role=sublessor&tab=matches"); // dropped once per load
    window.history.replaceState(null, "", "/");
  });
});

// S10 review round 1: a scenario load clears the toast stack, except the load's own result in Demo
// Control ("Loaded ..."), and a new toast of a group replaces the older one.
function Pusher() {
  const { push } = useToast();
  return (
    <>
      <button type="button" onClick={() => push({ title: "Thanks for telling us.", kind: "result" })}>
        result
      </button>
      <button type="button" onClick={() => push({ title: "A notice", kind: "notification" })}>
        notice
      </button>
      <button type="button" onClick={() => push({ title: "Loaded LIVE.", kind: "result", group: "scenario-load", keepOnLoad: true })}>
        load-live
      </button>
      <button type="button" onClick={() => push({ title: "Loaded MAIN.", kind: "result", group: "scenario-load", keepOnLoad: true })}>
        load-main
      </button>
    </>
  );
}

describe("S10 a scenario load clears the previous preset's toasts", () => {
  it("drops results and notices on a load, keeps the load's own toast, and replaces a group's older toast", async () => {
    const live = fakeLive();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <LiveProvider deps={live.deps}>
          <ToastProvider>
            <Pusher />
          </ToastProvider>
        </LiveProvider>
      </QueryClientProvider>,
    );
    await sleep(50);
    for (const name of ["load-live", "result", "notice"]) fireEvent.click(screen.getByRole("button", { name }));
    const stack = screen.getByRole("status", { name: "Notifications" });
    live.emit(change(2)); // an ordinary change keeps everything
    await sleep(20);
    expect(stack).toHaveTextContent("Thanks for telling us.");
    expect(stack).toHaveTextContent("A notice");
    fireEvent.click(screen.getByRole("button", { name: "load-main" })); // replaces "Loaded LIVE."
    await waitFor(() => expect(stack).not.toHaveTextContent("Loaded LIVE.")); // its exit finishes
    live.emit({ ...change(3), generation: "g2", scenario: null, reset: true });
    await waitFor(() => expect(stack).not.toHaveTextContent("Thanks for telling us."));
    expect(stack).not.toHaveTextContent("A notice");
    expect(stack).toHaveTextContent("Loaded MAIN.");
  });
});
