import type { Schemas } from "./client";

/** One `change` message from `GET /api/stream` (web/CLAUDE.md section 4.1). */
export type Change = Schemas["ChangeOut"];

export const STREAM_URL = "/api/stream";
export const SIGNATURE_URL = "/api/signature";
const CHANNEL = "roomr-live";
const LEADER_LOCK = "roomr-live-leader";

interface StreamLike {
  readonly readyState: number; // EventSource.CLOSED (2): it gave up and won't reconnect by itself
  addEventListener(type: string, listener: (event: MessageEvent<string>) => void): void;
  close(): void;
}

const CLOSED = 2;
export const RETAKE_MS = 2000; // a stream that closed for good is reopened after this long

interface ChannelLike {
  addEventListener(type: "message", listener: (event: MessageEvent<Change>) => void): void;
  postMessage(message: Change): void;
  close(): void;
}

interface LocksLike {
  request(name: string, options: { signal: AbortSignal }, callback: () => Promise<void>): Promise<unknown>;
}

export interface LiveDeps {
  /** null where EventSource doesn't exist (tests): the tab then only reads the signature once. */
  openStream: ((url: string) => StreamLike) | null;
  channel: ((name: string) => ChannelLike) | null;
  locks: LocksLike | null;
  fetchSignature: () => Promise<Change>;
}

export function browserDeps(): LiveDeps {
  return {
    openStream: typeof EventSource === "undefined" ? null : (url) => new EventSource(url),
    channel: typeof BroadcastChannel === "undefined" ? null : (name) => new BroadcastChannel(name),
    locks: typeof navigator !== "undefined" && "locks" in navigator ? (navigator.locks as LocksLike) : null,
    fetchSignature: async () => {
      const response = await fetch(SIGNATURE_URL, { headers: { Accept: "application/json" } });
      if (!response.ok) throw new Error(`signature ${response.status}`);
      return (await response.json()) as Change;
    },
  };
}

function isChange(value: unknown): value is Change {
  return typeof value === "object" && value !== null && "event_id" in value && "generation" in value;
}

/**
 * Follow the server's live stream: `onChange` gets every `change` message, starting with the
 * current signature.
 *
 * Browsers allow 6 connections per host for all tabs of one profile, and an EventSource holds one
 * for good, so one stream per window would starve the demo's four windows of connections (S1 review
 * round 2). Instead, the tabs of one browser elect a leader with the Web Locks API: only the leader
 * opens `/api/stream`, and it relays every message to the other tabs over a BroadcastChannel. When
 * the leader's tab closes, its lock is released and the next tab takes over, opening a new stream
 * whose first (`initial`) message tells everyone whether they missed something. Without Web Locks or
 * BroadcastChannel, each tab keeps its own stream.
 *
 * Returns the unsubscribe function.
 */
export function subscribeLive(onChange: (change: Change) => void, deps: LiveDeps = browserDeps()): () => void {
  let closed = false;
  const stop = new AbortController();
  const deliver = (change: unknown) => {
    if (!closed && isChange(change)) onChange(change);
  };
  const channel = deps.channel?.(CHANNEL) ?? null;
  channel?.addEventListener("message", (event) => deliver(event.data));
  deps.fetchSignature().then(deliver, () => undefined); // a baseline before the stream or the leader speaks

  const openStream = deps.openStream;
  let retake: ReturnType<typeof setTimeout> | undefined;
  const lead = () =>
    new Promise<void>((resolve) => {
      if (!openStream || closed) {
        resolve();
        return;
      }
      const source = openStream(STREAM_URL);
      const finish = () => {
        source.close();
        resolve(); // releases the leader lock
      };
      source.addEventListener("change", (event) => {
        let change: unknown;
        try {
          change = JSON.parse(event.data);
        } catch {
          return;
        }
        deliver(change);
        if (isChange(change)) channel?.postMessage(change);
      });
      // EventSource retries a dropped connection by itself; it only gives up (CLOSED) on an HTTP
      // error, such as a proxy's 502 while the API restarts. Then let go of the lead and try again,
      // so no tab is left holding the lock without a stream (review round 4).
      source.addEventListener("error", () => {
        if (source.readyState !== CLOSED) return;
        finish();
        if (!closed) retake = setTimeout(becomeLeader, RETAKE_MS);
      });
      stop.signal.addEventListener("abort", finish, { once: true });
    });

  function becomeLeader() {
    if (closed) return;
    if (deps.locks && channel) {
      // Waits while another tab leads; rejects with AbortError if this tab unsubscribes first.
      deps.locks.request(LEADER_LOCK, { signal: stop.signal }, lead).catch(() => undefined);
    } else {
      void lead();
    }
  }
  becomeLeader();

  return () => {
    closed = true;
    clearTimeout(retake);
    stop.abort();
    channel?.close();
  };
}
