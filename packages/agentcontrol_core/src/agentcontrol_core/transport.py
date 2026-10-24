"""Non-blocking telemetry transport.

Events are put on a bounded in-memory queue from agent hooks (O(1), never blocks).
A daemon thread drains it in batches and POSTs to ``/v1/events/batch`` with
exponential backoff + jitter on 429/5xx/network errors. When the queue is full the
event is dropped and counted; telemetry failure never affects agent execution.
"""

from __future__ import annotations

import logging
import queue
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

log = logging.getLogger("agentcontrol")

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


@dataclass
class TransportStats:
    enqueued: int = 0
    sent: int = 0
    dropped_queue_full: int = 0
    dropped_send_failed: int = 0
    rejected_by_server: int = 0
    batches_sent: int = 0
    batches_failed: int = 0

    def snapshot(self) -> dict[str, int]:
        return dict(self.__dict__)


class EventTransport:
    def __init__(
        self,
        *,
        endpoint: str,
        headers: dict[str, str],
        max_queue_size: int = 1000,
        max_batch_size: int = 100,
        flush_interval_s: float = 1.0,
        request_timeout_s: float = 2.0,
        max_retries: int = 3,
        http_client: httpx.Client | None = None,
        on_batch_sent: Callable[[], None] | None = None,
    ) -> None:
        self._endpoint = endpoint
        self._headers = headers
        self._queue: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max_queue_size)
        self._max_batch = max_batch_size
        self._interval = flush_interval_s
        self._max_retries = max_retries
        self._client = http_client or httpx.Client(timeout=request_timeout_s)
        self._on_batch_sent = on_batch_sent
        self.stats = TransportStats()
        self._stop = threading.Event()
        self._flush_requested = threading.Event()
        self._idle = threading.Event()
        self._idle.set()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # ---- producer side (called from agent hooks) -------------------------------------
    def enqueue(self, event: dict[str, Any]) -> bool:
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            self.stats.dropped_queue_full += 1
            if (
                self.stats.dropped_queue_full in (1, 100)
                or self.stats.dropped_queue_full % 1000 == 0
            ):
                log.warning(
                    "agentcontrol telemetry queue full; dropped=%d", self.stats.dropped_queue_full
                )
            return False
        self.stats.enqueued += 1
        self._idle.clear()
        self._ensure_started()
        if self._queue.qsize() >= self._max_batch:
            self._flush_requested.set()
        return True

    def _ensure_started(self) -> None:
        if self._thread is not None:
            return
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(
                    target=self._run, name="agentcontrol-telemetry", daemon=True
                )
                self._thread.start()

    # ---- consumer side --------------------------------------------------------------
    def _run(self) -> None:
        while not self._stop.is_set():
            self._flush_requested.wait(self._interval)
            self._flush_requested.clear()
            self._drain()
        self._drain()

    def _drain(self) -> None:
        while True:
            batch: list[dict[str, Any]] = []
            while len(batch) < self._max_batch:
                try:
                    batch.append(self._queue.get_nowait())
                except queue.Empty:
                    break
            if not batch:
                self._idle.set()
                return
            self._send(batch)
            if self._on_batch_sent:
                try:
                    self._on_batch_sent()
                except Exception:  # noqa: BLE001 - callbacks must never kill the sender
                    log.debug("agentcontrol on_batch_sent hook failed", exc_info=True)

    def _send(self, batch: list[dict[str, Any]]) -> None:
        delay = 0.2
        status: int | None = None
        err: httpx.HTTPError | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._client.post(
                    self._endpoint, json={"events": batch}, headers=self._headers
                )
            except httpx.HTTPError as exc:
                status, err = None, exc
            else:
                status, err = resp.status_code, None
                if 200 <= status < 300:
                    rejected = 0
                    try:
                        rejected = int(resp.json().get("rejected", 0))
                    except Exception:  # noqa: BLE001
                        rejected = 0
                    self.stats.sent += len(batch) - rejected
                    self.stats.rejected_by_server += rejected
                    self.stats.batches_sent += 1
                    return
                if status not in RETRYABLE_STATUS:
                    log.warning(
                        "agentcontrol telemetry batch rejected status=%s (not retried)", status
                    )
                    break
            if attempt < self._max_retries and not self._stop.is_set():
                time.sleep(delay + random.uniform(0, delay))
                delay = min(delay * 2, 5.0)
            else:
                log.debug("agentcontrol telemetry send failed status=%s err=%s", status, err)
        self.stats.dropped_send_failed += len(batch)
        self.stats.batches_failed += 1

    # ---- lifecycle ------------------------------------------------------------------
    def flush(self, timeout_s: float = 5.0) -> bool:
        """Best-effort flush; returns True if the queue drained before the deadline."""
        if self._thread is None:
            return self._queue.empty()
        self._flush_requested.set()
        return self._idle.wait(timeout_s)

    def close(self, timeout_s: float = 5.0) -> None:
        if self._stop.is_set():
            return
        self.flush(timeout_s)
        self._stop.set()
        self._flush_requested.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self._client.close()

    @property
    def queue_size(self) -> int:
        return self._queue.qsize()
