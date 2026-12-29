"""Límite de uso en memoria: como mucho N acciones por persona en un intervalo."""

import time
from collections import defaultdict, deque

_events: dict[str, deque[float]] = defaultdict(deque)


def allow(key: str, limit: int, seconds: int) -> bool:
    events, moment = _events[key], time.monotonic()
    while events and events[0] <= moment - seconds:
        events.popleft()
    if len(events) >= limit:
        return False
    events.append(moment)
    return True
