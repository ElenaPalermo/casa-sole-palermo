"""Replies from the hosts waiting for a website guest.

A browser cannot be "pushed" a message, so the chat asks for new replies
(GET /api/chat/replies) for a while after a handoff. Replies live in memory:
while the chat is polling, the server stays awake, so nothing is lost; a
reply for a guest who has closed the tab simply expires.
"""

import threading
import time
from collections.abc import Callable

MAX_REPLIES_PER_SESSION = 10


class WebInbox:
    def __init__(
        self,
        ttl_seconds: float = 30 * 60,
        max_sessions: int = 1000,
        clock: Callable[[], float] = time.monotonic,  # injectable for tests
    ) -> None:
        self.ttl = ttl_seconds
        self.max_sessions = max_sessions
        self._clock = clock
        self._boxes: dict[str, list[tuple[float, str]]] = {}
        self._lock = threading.Lock()

    def put(self, session_id: str, text: str) -> None:
        now = self._clock()
        with self._lock:
            self._drop_expired(now)
            if session_id not in self._boxes and len(self._boxes) >= self.max_sessions:
                return  # full: better to drop a reply than to grow without limit
            box = self._boxes.setdefault(session_id, [])
            box.append((now, text))
            del box[:-MAX_REPLIES_PER_SESSION]

    def take(self, session_id: str) -> list[str]:
        """Return the waiting replies (oldest first) and forget them."""
        now = self._clock()
        with self._lock:
            box = self._boxes.pop(session_id, [])
            return [text for created, text in box if now - created <= self.ttl]

    def _drop_expired(self, now: float) -> None:
        for session_id in [s for s, box in self._boxes.items() if now - box[-1][0] > self.ttl]:
            del self._boxes[session_id]

    def __len__(self) -> int:
        with self._lock:
            return len(self._boxes)
