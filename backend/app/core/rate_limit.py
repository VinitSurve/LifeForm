"""Lightweight thread-safe in-memory sliding-window rate limiter for Lambda & FastAPI.

Protects sensitive routes (/records/extract-ocr, /cloud/backup*, /ai/explain,
/simulator/what-if, /account/*) at ₹0 infrastructure cost without external Redis.
"""

from __future__ import annotations

from collections import deque
from threading import Lock
import time


class SlidingWindowRateLimiter:
    def __init__(self, window_seconds: int = 60, max_Tracked_keys: int = 4096):
        self.window_seconds = window_seconds
        self.max_tracked_keys = max_Tracked_keys
        self._lock = Lock()
        self._hits: dict[str, deque[float]] = {}

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def check_and_record(
        self,
        bucket_key: str,
        limit: int,
        now: float | None = None,
    ) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if limit <= 0:
            return True, 0
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        with self._lock:
            if len(self._hits) >= self.max_tracked_keys and bucket_key not in self._hits:
                # Prune expired buckets first; never discard active, unexpired caller quotas
                stale = [
                    k for k, dq in self._hits.items()
                    if not dq or dq[-1] <= cutoff
                ]
                for k in stale:
                    del self._hits[k]
                if len(self._hits) >= self.max_tracked_keys:
                    earliest_hit = min((dq[0] for dq in self._hits.values() if dq), default=ts)
                    retry_after = max(1, int(earliest_hit + self.window_seconds - ts) + 1)
                    return False, retry_after

            dq = self._hits.setdefault(bucket_key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(self.window_seconds - (ts - dq[0])) + 1)
                return False, retry_after
            dq.append(ts)
            return True, 0


rate_limiter = SlidingWindowRateLimiter()
