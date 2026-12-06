"""Polite request throttling for Yahoo Finance.

Yahoo has no published limits and starts answering HTTP 429 ("Too Many
Requests") when one IP hammers it. To stay well under the radar every single
request goes through ONE shared limiter that enforces:

  * a steady average rate (requests per second) with random jitter, so the
    traffic doesn't look like a perfectly-timed bot,
  * a rolling hourly cap,
  * an automatic cool-down when Yahoo pushes back: the whole scan pauses
    (60s, 2min, 5min, 10min ...) and the request rate is permanently halved
    for the rest of the run. After too many strikes the scan stops and keeps
    whatever it has already collected.
"""
import random
import threading
import time
from collections import deque

PROFILES = {
    # name: (requests/sec, worker threads, max requests per rolling hour)
    "gentle":   (1.5, 2, 4000),
    "balanced": (3.0, 3, 7000),
    "fast":     (6.0, 4, 12000),
}


class RateLimited(Exception):
    """Raised when the limiter has given up after repeated 429s."""


class RateLimiter:
    def __init__(self, per_sec=3.0, hourly_cap=7000, jitter=0.35, max_strikes=5):
        self.base_rate = per_sec
        self.rate = per_sec
        self.hourly_cap = hourly_cap
        self.jitter = jitter
        self.max_strikes = max_strikes
        self._lock = threading.Lock()
        self._next_slot = 0.0
        self._pause_until = 0.0
        self._history = deque()          # timestamps of the last hour's requests
        self.strikes = 0
        self.total = 0
        self.pauses = 0
        self.cancelled = False
        self.on_event = None             # callback(str) for status messages

    # ------------------------------------------------------------------ #
    def _emit(self, msg):
        if self.on_event:
            try:
                self.on_event(msg)
            except Exception:
                pass

    def acquire(self):
        """Block until this thread may send one request."""
        while True:
            if self.cancelled:
                raise RateLimited("cancelled")
            with self._lock:
                now = time.time()
                # drop entries older than an hour
                while self._history and now - self._history[0] > 3600:
                    self._history.popleft()
                wait = 0.0
                if now < self._pause_until:
                    wait = self._pause_until - now
                elif self.hourly_cap and len(self._history) >= self.hourly_cap:
                    wait = 3600 - (now - self._history[0]) + 1
                elif now < self._next_slot:
                    wait = self._next_slot - now
                else:
                    interval = 1.0 / self.rate
                    # jitter: each gap is interval * (1 ± jitter)
                    gap = interval * (1 + random.uniform(-self.jitter, self.jitter))
                    self._next_slot = now + gap
                    self._history.append(now)
                    self.total += 1
                    return
            time.sleep(min(wait, 1.0))

    def success(self):
        """Call after a request that worked; slowly forgives old strikes."""
        with self._lock:
            if self.strikes and random.random() < 0.002:
                self.strikes -= 1

    def throttled(self):
        """Call when Yahoo answered 429 / 'Too Many Requests'."""
        with self._lock:
            self.strikes += 1
            self.pauses += 1
            if self.strikes > self.max_strikes:
                self.cancelled = True
                raise RateLimited("Yahoo kept rate-limiting; stopped to protect your IP. "
                                  "Wait ~1 hour, then run again on the 'gentle' profile.")
            cool = [60, 120, 300, 600, 900][min(self.strikes - 1, 4)]
            self._pause_until = time.time() + cool
            self.rate = max(0.5, self.rate / 2)
        self._emit(f"Yahoo asked us to slow down - pausing {cool}s and "
                   f"dropping to {self.rate:.1f} req/s.")

    def requests_last_hour(self):
        with self._lock:
            now = time.time()
            return sum(1 for t in self._history if now - t <= 3600)

    def paused_for(self):
        return max(0.0, self._pause_until - time.time())


def looks_rate_limited(err) -> bool:
    s = f"{type(err).__name__} {err}".lower()
    return ("ratelimit" in s or "rate limit" in s or "too many requests" in s
            or "429" in s)
