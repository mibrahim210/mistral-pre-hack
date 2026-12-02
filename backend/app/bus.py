"""In-process publish/subscribe for WebSocket clients."""
import asyncio
import json


class Bus:
    def __init__(self):
        self._queues: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._queues.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue):
        self._queues.discard(q)

    def publish(self, kind: str, data: dict):
        msg = json.dumps({"type": kind, "data": data}, default=str)
        for q in list(self._queues):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:   # slow client: drop its oldest message
                try:
                    q.get_nowait()
                    q.put_nowait(msg)
                except Exception:
                    pass


bus = Bus()
