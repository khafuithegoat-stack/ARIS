"""Bounded, monotonic event history for the local UI poller."""
from collections import deque
import threading
import time


class EventLog:
    def __init__(self, limit=4000):
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("event history limit must be a positive integer")
        self.limit = limit
        self._items = deque(maxlen=limit)
        self._next_id = 0
        self.lock = threading.Lock()

    def append(self, event):
        with self.lock:
            item = dict(event, id=self._next_id, t=time.time())
            self._next_id += 1
            self._items.append(item)
            return item["id"]

    def since(self, event_id):
        with self.lock:
            oldest = self._items[0]["id"] if self._items else self._next_id
            return oldest, [dict(item) for item in self._items if item["id"] >= event_id]

    def __len__(self):
        with self.lock:
            return len(self._items)
