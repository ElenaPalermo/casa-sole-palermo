"""In-memory conversation history: the last few turns of every session.

Enough for one server: the history is lost when the server restarts or Cloud Run
scales to zero, which is fine for a chat that is forgotten after 30 minutes anyway.
With several servers it would move to Redis (same ConversationStore port).
"""

import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from app.core.models import Turn


class InMemoryConversationStore:
    def __init__(
        self,
        max_turns: int = 3,
        ttl_seconds: float = 30 * 60,
        max_sessions: int = 1000,
        clock: Callable[[], float] = time.monotonic,  # injectable for tests
    ) -> None:
        self.max_turns = max_turns
        self.ttl = ttl_seconds
        self.max_sessions = max_sessions
        self._clock = clock
        # session id -> (last activity time, turns); ordered from least to most recently used
        self._sessions: OrderedDict[str, tuple[float, deque[Turn]]] = OrderedDict()
        self._lock = threading.Lock()  # requests run in parallel threads

    def history(self, session_id: str) -> list[Turn]:
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None:
                return []
            last_seen, turns = entry
            if self._clock() - last_seen > self.ttl:
                del self._sessions[session_id]  # silence for too long: start over
                return []
            return list(turns)

    def add(self, session_id: str, turn: Turn) -> None:
        now = self._clock()
        with self._lock:
            entry = self._sessions.pop(session_id, None)
            if entry is None or now - entry[0] > self.ttl:
                turns: deque[Turn] = deque(maxlen=self.max_turns)
            else:
                turns = entry[1]
            turns.append(turn)
            self._sessions[session_id] = (now, turns)  # now the most recently used
            while len(self._sessions) > self.max_sessions:
                self._sessions.popitem(last=False)  # forget the least recently used session

    def __len__(self) -> int:
        with self._lock:
            return len(self._sessions)
