from __future__ import annotations

import time
from collections import OrderedDict

from .principals import SdkPrincipal


class KeyCache:
    """prefix -> (principal, key_hash) with a short TTL so revocation propagates quickly."""

    def __init__(self, ttl_s: float, max_items: int = 10_000) -> None:
        self.ttl = ttl_s
        self.max_items = max_items
        self._items: OrderedDict[str, tuple[float, SdkPrincipal, str]] = OrderedDict()
        self._last_used_flush: dict[str, float] = {}

    def get(self, prefix: str) -> tuple[SdkPrincipal, str] | None:
        item = self._items.get(prefix)
        if item is None:
            return None
        ts, principal, key_hash = item
        if time.monotonic() - ts > self.ttl:
            self._items.pop(prefix, None)
            return None
        return principal, key_hash

    def put(self, prefix: str, principal: SdkPrincipal, key_hash: str) -> None:
        self._items[prefix] = (time.monotonic(), principal, key_hash)
        self._items.move_to_end(prefix)
        while len(self._items) > self.max_items:
            self._items.popitem(last=False)

    def invalidate(self, prefix: str) -> None:
        self._items.pop(prefix, None)

    def should_touch(self, prefix: str, every_s: float = 60.0) -> bool:
        now = time.monotonic()
        if now - self._last_used_flush.get(prefix, 0.0) >= every_s:
            self._last_used_flush[prefix] = now
            return True
        return False
