import { describe, expect, it, vi } from "vitest";
import { RETAKE_MS, subscribeLive, type Change, type LiveDeps } from "../src/api/live";

const change = (event_id: number, extra: Partial<Change> = {}): Change => ({
  generation: "g1",
  scenario: "LIVE",
  event_id,
  reset: false,
  initial: false,
  events: [],
  ...extra,
});

function at<T>(list: T[], index: number): T {
  const item = list[index];
  if (item === undefined) throw new Error(`nothing at ${index}`);
  return item;
}

class FakeStream {
  listeners: Record<string, ((event: MessageEvent<string>) => void)[]> = {};
  closed = false;
  readyState = 1;
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void) {
    (this.listeners[type] ??= []).push(listener);
  }
  emit(data: unknown) {
    for (const l of this.listeners.change ?? []) l({ data: JSON.stringify(data) } as MessageEvent<string>);
  }
  fail(readyState: number) {
    this.readyState = readyState;
    for (const l of this.listeners.error ?? []) l({} as MessageEvent<string>);
  }
  close() {
    this.closed = true;
    this.readyState = 2;
  }
}

class FakeChannel {
  listeners: ((event: MessageEvent<Change>) => void)[] = [];
  posted: Change[] = [];
  closed = false;
  addEventListener(_type: "message", listener: (event: MessageEvent<Change>) => void) {
    this.listeners.push(listener);
  }
  receive(data: Change) {
    for (const l of this.listeners) l({ data } as MessageEvent<Change>);
  }
  postMessage(message: Change) {
    this.posted.push(message);
  }
  close() {
    this.closed = true;
  }
}

function deps(options: { leader: boolean; locks?: boolean }) {
  const streams: FakeStream[] = [];
  const channel = new FakeChannel();
  let release: (() => void) | null = null;
  const d: LiveDeps = {
    openStream: () => {
      const s = new FakeStream();
      streams.push(s);
      return s;
    },
    channel: () => channel,
    locks:
      options.locks === false
        ? null
        : {
            request: (_name, { signal }, callback) =>
              new Promise((resolve, reject) => {
                if (options.leader) {
                  void callback().then(resolve);
                } else {
                  release = () => void callback().then(resolve);
                  signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
                }
              }),
          },
    fetchSignature: vi.fn(async () => change(1, { initial: true })),
  };
  return { d, streams, channel, grant: () => release?.() };
}

describe("S1 one live stream per browser (review round 2)", () => {
  it("the leader tab opens the stream, delivers changes and relays them to the other tabs", async () => {
    const { d, streams, channel } = deps({ leader: true });
    const seen: number[] = [];
    const stop = subscribeLive((c) => seen.push(c.event_id ?? -1), d);
    await vi.waitFor(() => expect(seen).toEqual([1])); // the baseline signature
    expect(streams).toHaveLength(1);
    at(streams, 0).emit(change(5));
    expect(seen).toEqual([1, 5]);
    expect(channel.posted.map((c) => c.event_id)).toEqual([5]);
    stop();
    expect(at(streams, 0).closed).toBe(true);
    expect(channel.closed).toBe(true);
    at(streams, 0).emit(change(6));
    expect(seen).toEqual([1, 5]);
  });

  it("a follower tab opens no stream and hears the leader over the channel", async () => {
    const { d, streams, channel } = deps({ leader: false });
    const seen: number[] = [];
    const stop = subscribeLive((c) => seen.push(c.event_id ?? -1), d);
    await vi.waitFor(() => expect(seen).toEqual([1]));
    expect(streams).toHaveLength(0);
    channel.receive(change(7));
    channel.receive({ nonsense: true } as unknown as Change); // ignored
    expect(seen).toEqual([1, 7]);
    stop();
  });

  it("a follower takes over when the leader's tab closes", async () => {
    const { d, streams, grant } = deps({ leader: false });
    const seen: number[] = [];
    const stop = subscribeLive((c) => seen.push(c.event_id ?? -1), d);
    expect(streams).toHaveLength(0);
    grant();
    await vi.waitFor(() => expect(streams).toHaveLength(1));
    at(streams, 0).emit(change(9, { initial: true }));
    expect(seen).toContain(9);
    stop();
    expect(at(streams, 0).closed).toBe(true);
  });

  it("a leader whose stream closes for good lets go and opens a new one (review round 4)", async () => {
    vi.useFakeTimers();
    try {
      const { d, streams } = deps({ leader: true });
      const stop = subscribeLive(() => undefined, d);
      expect(streams).toHaveLength(1);
      at(streams, 0).fail(0); // CONNECTING: EventSource retries by itself
      expect(at(streams, 0).closed).toBe(false);
      at(streams, 0).fail(2); // CLOSED: it gave up
      expect(at(streams, 0).closed).toBe(true);
      await vi.advanceTimersByTimeAsync(RETAKE_MS);
      expect(streams).toHaveLength(2);
      stop();
      expect(at(streams, 1).closed).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("without Web Locks each tab keeps its own stream", async () => {
    const { d, streams } = deps({ leader: false, locks: false });
    const stop = subscribeLive(() => undefined, d);
    expect(streams).toHaveLength(1);
    stop();
    expect(at(streams, 0).closed).toBe(true);
  });
});
