"""Server-sent events for a run: replay from `after`, then follow until the run pauses or ends."""

import json
from collections.abc import AsyncIterator

from opspilot.api.runs import RunRecord


def frame(event: dict) -> str:
    return f"id: {event['id']}\nevent: {event['event']}\ndata: {json.dumps(event['data'], default=str)}\n\n"


async def follow(rec: RunRecord, after: int = 0) -> AsyncIterator[str]:
    """Stops after an interrupt, done or error event: a client reconnects with ?after=<last id>."""
    sent = after
    while True:
        while sent < len(rec.events):
            event = rec.events[sent]
            sent += 1
            yield frame(event)
        if rec.paused_or_over and sent >= len(rec.events):
            return
        await rec.changed.wait()
