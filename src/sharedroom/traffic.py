"""Small in-memory token buckets; keys and counters are never exposed to clients."""

import threading
import time
from collections import OrderedDict

from sharedroom.errors import RoomError


class RequestLimits:
    def __init__(self, max_entries: int = 4096):
        self.entries: OrderedDict[tuple[str, str], tuple[float, float]] = OrderedDict()
        self.max_entries = max_entries
        self.lock = threading.Lock()

    def check(self, group: str, identity: str, *, per_minute: int, burst: int) -> None:
        with self.lock:
            now = time.monotonic()
            key = (group, identity)
            tokens, previous = self.entries.pop(key, (float(burst), now))
            tokens = min(float(burst), tokens + max(0, now - previous) * per_minute / 60)
            allowed = tokens >= 1
            self.entries[key] = (tokens - 1 if allowed else tokens, now)
            while len(self.entries) > self.max_entries:
                self.entries.popitem(last=False)
            if not allowed:
                raise RoomError(
                    429, "REQUEST_RATE_LIMIT", "Too many requests. Wait briefly and try again."
                )
