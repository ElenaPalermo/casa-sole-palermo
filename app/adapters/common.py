"""Small helpers shared by the messaging adapters (WhatsApp, Telegram)."""

import threading
from collections import deque


class RecentIds:
    """Remembers the last N message ids. Platforms may deliver the same message twice."""

    def __init__(self, size: int = 1000) -> None:
        self._order: deque[str] = deque(maxlen=size)
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def is_new(self, message_id: str) -> bool:
        with self._lock:
            if message_id in self._seen:
                return False
            if len(self._order) == self._order.maxlen:
                self._seen.discard(self._order[0])  # the oldest id is about to drop out
            self._order.append(message_id)
            self._seen.add(message_id)
            return True
