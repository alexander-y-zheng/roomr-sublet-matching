"""Live sync (web/CLAUDE.md section 4.1): `GET /api/stream` is a server-sent event stream.

One background task per app polls `queries.change_signature()` (reset generation, scenario,
newest event id) every 400 ms and pushes a `change` message to every listener whenever it
changes, with the kinds and notify lists of the events since the last one. Every state change
writes an event (R-LOG-01), so a new event is the one signal any change in another window gives.
Listeners get a `heartbeat` every 15 s, and the stream asks EventSource to reconnect after 1 s.

The poller starts with the first listener and keeps running for the app's lifetime, so a server
that no window has opened yet (the API tests) never touches the database in the background.
"""

import asyncio
import collections
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from core import queries
from schemas import ChangeOut, EventBriefOut

log = logging.getLogger("roomr.api.live")

POLL_SECONDS = 0.4
HEARTBEAT_SECONDS = 15.0
RETRY_MS = 1000
HISTORY = 64  # changes kept for a listener that wakes up after several


def _change(signature: tuple, previous: tuple | None, events: list[queries.EventBrief], *, initial: bool) -> dict[str, Any]:
    generation, scenario, event_id = signature
    reset = previous is not None and previous[0] != generation
    return ChangeOut(generation=generation, scenario=scenario, event_id=event_id, reset=reset, initial=initial,
                     events=[EventBriefOut.model_validate(e) for e in events]).model_dump(mode="json")


class Broadcaster:
    """The shared poller and the changes it has seen, numbered by `version`."""

    def __init__(self, poll_seconds: float = POLL_SECONDS):
        self.poll_seconds = poll_seconds
        self.version = 0
        self.signature: tuple | None = None
        self.history: collections.deque[tuple[int, dict[str, Any]]] = collections.deque(maxlen=HISTORY)
        self._changed: asyncio.Condition | None = None
        self._ready: asyncio.Event | None = None
        self._task: asyncio.Task | None = None

    def _ensure_started(self) -> None:
        if self._task is None or self._task.done():
            self._changed = asyncio.Condition()
            self._ready = asyncio.Event()
            self._task = asyncio.create_task(self._poll(), name="roomr-live-poll")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001 - stopping; nothing to report
                pass
            self._task = None

    async def _poll(self) -> None:
        assert self._changed is not None and self._ready is not None
        while True:
            try:
                signature = await run_in_threadpool(queries.change_signature)
                if signature != self.signature:
                    previous = self.signature
                    events: list[queries.EventBrief] = []
                    if previous is not None and previous[0] == signature[0]:
                        events = await run_in_threadpool(queries.events_after, previous[2])
                    change = _change(signature, previous, events, initial=False)
                    async with self._changed:
                        self.signature = signature
                        self.version += 1
                        self.history.append((self.version, change))
                        self._changed.notify_all()
                self._ready.set()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - a failed poll (a reset mid-read) is retried next tick
                log.exception("Live poll failed; retrying.")
            await asyncio.sleep(self.poll_seconds)

    async def baseline(self) -> tuple[int, dict[str, Any]]:
        """Start the poller if needed, wait for its first reading, and return (version, the
        current signature as an `initial` message)."""
        self._ensure_started()
        assert self._ready is not None
        await self._ready.wait()
        signature = self.signature or (None, None, None)
        return self.version, _change(signature, None, [], initial=True)

    async def changes_after(self, version: int, timeout: float) -> list[tuple[int, dict[str, Any]]]:
        """The changes after `version`, waiting up to `timeout` seconds for one (empty on timeout)."""
        assert self._changed is not None
        async with self._changed:
            try:
                await asyncio.wait_for(self._changed.wait_for(lambda: self.version > version), timeout)
            except TimeoutError:
                return []
            return [(v, c) for v, c in self.history if v > version]


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


async def _stream(request: Request, broadcaster: Broadcaster, heartbeat: float) -> AsyncIterator[str]:
    seen, last = await broadcaster.baseline()
    yield f"retry: {RETRY_MS}\n\n"
    yield _sse("change", last)
    while not await request.is_disconnected():
        changes = await broadcaster.changes_after(seen, heartbeat)
        if not changes:
            yield _sse("heartbeat", {"event_id": last["event_id"]})
            continue
        for seen, last in changes:
            yield _sse("change", last)


router = APIRouter(prefix="/api", tags=["session"])


@router.get("/stream", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}},
                             "description": "`change` messages (ChangeOut as JSON) and `heartbeat` messages."}})
async def stream(request: Request) -> StreamingResponse:
    """Live sync: a `change` message (`ChangeOut`) on connect and whenever another window changes
    anything, and a `heartbeat` every 15 s. Clients invalidate their cached reads on `change`."""
    app = request.app
    return StreamingResponse(_stream(request, app.state.broadcaster, app.state.heartbeat_seconds),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/signature", response_model=ChangeOut)
def signature() -> ChangeOut:
    """The current change signature, as the stream's first message: a fallback for a client whose
    stream is reconnecting."""
    return ChangeOut.model_validate(_change(queries.change_signature(), None, [], initial=True))
