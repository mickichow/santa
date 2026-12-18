"""Opt-in local polling. No shell, model or external service is launched."""

import time

from .board import apply
from .rules import require


def watch(board, token, *, interval=10, ticks=None, preview=False, sleep=time.sleep):
    """Yield the initial queue and changes. Each tick uses a new board transaction."""
    require(type(interval) is int and interval >= 1, "Interval must be at least one second")
    require(ticks is None or (type(ticks) is int and ticks > 0), "Ticks must be positive")
    previous = None
    while True:
        result = apply(board, token, {"op": "queue" if preview else "dispatch"})
        # An idle tick has no changes. Expiry predictions in previews move with the clock.
        summary = (result["paused"], result["workers"], result["waiting"],
                   [{k: v for k, v in o.items() if k != "expires"} for o in result["offers"]])
        if summary != previous:
            yield result
            previous = summary
        if ticks is not None:
            ticks -= 1
            if ticks == 0:
                return
        sleep(interval)
