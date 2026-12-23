import asyncio
import json
from contextvars import ContextVar

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

sink = ContextVar("turn_events", default=None)


def emit(kind, data):
    callback = sink.get()
    if callback:
        callback(kind, data)


def frame(event_id, kind, data):
    return f"id: {event_id}\nevent: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def reserve(app, uid):
    counts = app.state.stream_counts
    if counts.get(uid, 0) >= 6:
        raise HTTPException(429)
    counts[uid] = counts.get(uid, 0) + 1

    def release():
        counts[uid] -= 1
        if not counts[uid]:
            del counts[uid]

    return release


def response(iterator):
    return StreamingResponse(
        iterator,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


async def queued(queue):
    while True:
        try:
            item = await asyncio.wait_for(queue.get(), 10)
        except TimeoutError:
            yield ": heartbeat\n\n"
            continue
        if item is None:
            break
        yield item
