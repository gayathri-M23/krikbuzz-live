"""Thread-safe WebSocket pub/sub hub with gap-free, duplicate-free reconnect replay."""

import json
import logging
import queue
import threading
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

from cricket import serialize_ball_row
from db import get_conn

logger = logging.getLogger(__name__)


class WebSocketHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: Dict[str, Set[queue.Queue]] = defaultdict(set)

    def register(self, match_id: str) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=1000)
        with self._lock:
            self._subscribers[match_id].add(q)
        return q

    def unregister(self, match_id: str, q: queue.Queue) -> None:
        with self._lock:
            subs = self._subscribers.get(match_id)
            if subs and q in subs:
                subs.discard(q)
                if not subs:
                    self._subscribers.pop(match_id, None)

    def broadcast(self, match_id: str, payload: Dict[str, Any]) -> None:
        """Broadcast JSON payload to all active subscribers of match_id."""
        with self._lock:
            subs = list(self._subscribers.get(match_id, ()))
        if not subs:
            return

        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                # Drop oldest event so slow consumers never block producers
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except Exception:
                    pass

    def active_connections(self, match_id: Optional[str] = None) -> int:
        with self._lock:
            if match_id:
                return len(self._subscribers.get(match_id, ()))
            return sum(len(s) for s in self._subscribers.values())


hub = WebSocketHub()


def stream_match_events(ws, match_id: str, since_seq: Optional[int]) -> None:
    """
    Gap-free, duplicate-free WebSocket replay + live stream:
    1. Subscribe & buffer incoming live events FIRST (before DB query).
    2. Query SQLite for all balls with seq > since_seq in ascending order.
    3. Send every missed ball first, tracking last_sent_seq.
    4. Flush buffered live events, skipping any ball with seq <= last_sent_seq.
    5. Stream live events as they arrive until disconnect.
    """
    sub_queue = hub.register(match_id)
    last_sent_seq = 0
    try:
        conn = get_conn()
        try:
            if since_seq is None:
                row = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM balls WHERE match_id = ?",
                    (match_id,),
                ).fetchone()
                last_sent_seq = int(row["max_seq"])
                missed_rows: List[Any] = []
            else:
                last_sent_seq = max(0, int(since_seq))
                missed_rows = conn.execute(
                    """
                    SELECT * FROM balls
                    WHERE match_id = ? AND seq > ?
                    ORDER BY seq ASC
                    """,
                    (match_id, last_sent_seq),
                ).fetchall()
        finally:
            conn.close()

        # Step 3: Send missed balls from DB in strictly ascending seq order
        for row in missed_rows:
            ball = serialize_ball_row(row)
            seq = ball["seq"]
            if seq > last_sent_seq:
                ws.send(json.dumps({"type": "ball", **ball}))
                last_sent_seq = seq

        # Step 4: Flush buffered live events arrived during replay, deduplicating by seq
        buffered: List[Dict[str, Any]] = []
        while True:
            try:
                buffered.append(sub_queue.get_nowait())
            except queue.Empty:
                break

        for event in buffered:
            if event.get("type") == "ball":
                seq = int(event.get("seq", 0))
                if seq <= last_sent_seq:
                    continue
                last_sent_seq = seq
            ws.send(json.dumps(event))

        # Step 5: Live streaming loop
        while True:
            try:
                event = sub_queue.get(timeout=20.0)
            except queue.Empty:
                # Periodic keepalive ping frame
                ws.send(json.dumps({"type": "ping", "last_seq": last_sent_seq}))
                continue

            if event.get("type") == "ball":
                seq = int(event.get("seq", 0))
                if seq <= last_sent_seq:
                    continue
                last_sent_seq = seq

            ws.send(json.dumps(event))
    except Exception:
        # Normal disconnect / broken pipe
        pass
    finally:
        hub.unregister(match_id, sub_queue)
