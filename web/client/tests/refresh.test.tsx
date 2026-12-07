import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LiveProvider, REFRESH_WAIT_MS } from "../src/api/LiveProvider";
import type { Change, LiveDeps } from "../src/api/live";

// S9: a live change refreshes every cached read without cancelling a read already on its way, so a
// swipe's own deck read is not restarted; it is read again once it lands. A read still out after
// REFRESH_WAIT_MS is restarted, and so is one that began during the wait when a later change came in.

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

/** A read the test settles by hand: each call is recorded with its abort signal. */
function controlled() {
  const calls: { signal: AbortSignal; resolve: (v: number) => void }[] = [];
  const fn = ({ signal }: { signal: AbortSignal }) =>
    new Promise<number>((resolve) => {
      calls.push({ signal, resolve });
    });
  return { calls, fn };
}

function Reader({ name, fn }: { name: string; fn: (ctx: { signal: AbortSignal }) => Promise<number> }) {
  const q = useQuery({ queryKey: [name], queryFn: fn, staleTime: Infinity });
  return <p>{`${name}:${q.data ?? "-"}`}</p>;
}

async function setup(readers: { name: string; fn: (ctx: { signal: AbortSignal }) => Promise<number> }[]) {
  const live = fakeLive();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <LiveProvider deps={live.deps}>
        {readers.map((r) => (
          <Reader key={r.name} name={r.name} fn={r.fn} />
        ))}
      </LiveProvider>
    </QueryClientProvider>,
  );
  return { live, client };
}

const sleep = (ms: number) => act(() => new Promise((r) => setTimeout(r, ms)));

describe("S9 live refresh keeps reads on their way", () => {
  it("a read on its way when a change arrives is not restarted; it lands, then it is read again", async () => {
    const deck = controlled();
    const { live } = await setup([{ name: "deck", fn: deck.fn }]);
    await waitFor(() => expect(deck.calls).toHaveLength(1));
    deck.calls[0]?.resolve(1); // the first read lands; the baseline signature may refresh it once
    await sleep(REFRESH_WAIT_MS + 50);
    deck.calls.slice(1).forEach((c, i) => c.resolve(10 + i));
    await sleep(20);
    const settled = deck.calls.length;
    // A read on its way (this window's own, after its action) when another change arrives:
    // refetch by invalidation as SwipeDeck does after its POST.
    live.emit(change(2));
    await waitFor(() => expect(deck.calls.length).toBe(settled + 1));
    const own = deck.calls[settled];
    live.emit(change(3));
    await sleep(100);
    expect(deck.calls.length).toBe(settled + 1); // not restarted
    expect(own?.signal.aborted).toBe(false);
    own?.resolve(42);
    await waitFor(() => expect(deck.calls.length).toBe(settled + 2)); // read once more after it landed
    expect(own?.signal.aborted).toBe(false);
  });

  it("a read still out after the wait is restarted", async () => {
    const deck = controlled();
    const { live, client } = await setup([{ name: "deck", fn: deck.fn }]);
    await waitFor(() => expect(deck.calls.length).toBeGreaterThan(0));
    // Let the first read land (TanStack never cancels a first load that has no data yet; it is
    // shared instead) and the baseline's refresh settle.
    for (let i = 0; i < 2; i++) {
      deck.calls.forEach((c) => c.resolve(1));
      await sleep(REFRESH_WAIT_MS + 50);
    }
    deck.calls.forEach((c) => c.resolve(1));
    await sleep(20);
    const refetched = client.refetchQueries({ queryKey: ["deck"] });
    await waitFor(() => expect(deck.calls[deck.calls.length - 1]?.signal.aborted).toBe(false));
    const slow = deck.calls[deck.calls.length - 1];
    const before = deck.calls.length;
    live.emit(change(2));
    await sleep(REFRESH_WAIT_MS + 100);
    expect(slow?.signal.aborted).toBe(true); // it may predate the change: restarted
    expect(deck.calls.length).toBe(before + 1);
    deck.calls.forEach((c) => c.resolve(3));
    await act(() => refetched);
  });

  it("a later change during the wait restarts a read that began in between", async () => {
    const deck = controlled();
    const other = controlled();
    const { live, client } = await setup([
      { name: "deck", fn: deck.fn },
      { name: "other", fn: other.fn },
    ]);
    await waitFor(() => expect(deck.calls.length).toBeGreaterThan(0));
    await waitFor(() => expect(other.calls.length).toBeGreaterThan(0));
    // Let the mount's reads land and the baseline's refresh settle.
    for (let i = 0; i < 3; i++) {
      deck.calls.forEach((c) => c.resolve(1));
      other.calls.forEach((c) => c.resolve(1));
      await sleep(REFRESH_WAIT_MS + 50);
    }
    deck.calls.forEach((c) => c.resolve(1));
    other.calls.forEach((c) => c.resolve(1));
    await sleep(20);
    // Change 1 arrives with the deck read on its way: the refresh waits for it.
    void act(() => client.refetchQueries({ queryKey: ["deck"] }));
    await waitFor(() => expect(deck.calls[deck.calls.length - 1]?.signal.aborted).toBe(false));
    const waitedOn = deck.calls[deck.calls.length - 1];
    live.emit(change(5));
    // During the wait, another read starts, and then change 2 arrives (the read may predate it).
    void act(() => client.refetchQueries({ queryKey: ["other"] }));
    await waitFor(() => expect(other.calls.length).toBeGreaterThan(1));
    const between = other.calls[other.calls.length - 1];
    const otherCalls = other.calls.length;
    live.emit(change(6));
    waitedOn?.resolve(2); // the wait ends
    await waitFor(() => expect(between?.signal.aborted).toBe(true));
    expect(other.calls.length).toBe(otherCalls + 1); // restarted, so it carries change 2
  });
});
