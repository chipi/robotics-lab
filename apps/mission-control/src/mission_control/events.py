"""The live stream (RFC-0014 §3.2.2): every event gets a sequence number, so a client that dropped asks
for what it missed. A ring of the latest events is kept in memory; the durable record of a goal run
is in the store, not here."""

import threading
import time

RING = 5000


class EventBus:
    def __init__(self, wall=time.time, size: int = RING):
        self._wall = wall
        self._size = size
        self._events: list = []
        self._seq = 0
        self._cond = threading.Condition()
        self._listeners: list = []

    @property
    def seq(self) -> int:
        with self._cond:
            return self._seq

    def listen(self, fn) -> None:
        """Call `fn(event)` for every event emitted from now on, on the emitting thread."""
        self._listeners.append(fn)

    def emit(self, kind: str, robot: str | None = None, **data) -> dict:
        with self._cond:
            self._seq += 1
            event = {"seq": self._seq, "t": round(self._wall(), 3), "kind": kind, "robot": robot, **data}
            self._events.append(event)
            if len(self._events) > self._size:
                del self._events[: len(self._events) - self._size]
            self._cond.notify_all()
        for fn in self._listeners:
            fn(event)
        return event

    def since(self, seq: int, limit: int = 1000) -> tuple:
        """(events after `seq`, gap). `gap` is true when the ring no longer holds everything after it, or when `seq` is
        ahead of the bus (a client that last saw a bus from before a restart): then the ring is replayed from its start."""
        with self._cond:
            if seq > self._seq:
                return list(self._events[:limit]), True
            if not self._events:
                return [], seq < self._seq
            gap = self._events[0]["seq"] > seq + 1
            return [e for e in self._events if e["seq"] > seq][:limit], gap

    def recent(self, since: int | None = None, kinds=None, robot: str | None = None, limit: int = 100) -> tuple:
        """(events, gap) for a client that reads the ring in one call. The filters apply before `limit`. With `since`: the first
        `limit` after it, so a client pages forward; without: the newest `limit`. `gap` as in `since`, and without one it is true
        once the ring has dropped anything: older events exist that this cannot show."""
        with self._cond:
            if since is not None and since > self._seq:
                pool, gap = list(self._events), True
            else:
                after = 0 if since is None else since
                pool = [e for e in self._events if e["seq"] > after]
                gap = self._events[0]["seq"] > after + 1 if self._events else after < self._seq
        pool = [e for e in pool if (kinds is None or e["kind"] in kinds) and (robot is None or e["robot"] == robot)]
        return (pool[-limit:] if since is None else pool[:limit]), gap

    def wait(self, seq: int, timeout: float) -> bool:
        """Block until an event after `seq` exists or the timeout passes."""
        with self._cond:
            return self._cond.wait_for(lambda: self._seq > seq, timeout)

    def wake(self) -> None:
        """Let waiting streams look at their stop flag."""
        with self._cond:
            self._cond.notify_all()
