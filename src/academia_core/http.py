"""Shared HTTP plumbing: GET with exponential backoff, and a thread-safe
throttle for rate-sensitive hosts.

Carved from Prior: the backoff loop generalises `_get` in
src/prior/sources/semanticscholar.py; the throttle is `_throttle` from
src/prior/fulltext.py.
"""

from __future__ import annotations

import threading
import time

import requests

from . import config

RETRY_STATUSES = (429, 500, 502, 503, 504)


def get_with_backoff(url: str, *, params: dict | None = None,
                     headers: dict | None = None, tries: int = 6,
                     base_delay: float = 3.0, timeout: int | None = None,
                     session: requests.Session | None = None,
                     sleep=time.sleep) -> requests.Response:
    """GET with exponential backoff on 429/5xx. Raises on a non-retryable
    error status or after exhausting retries — the caller decides whether a
    failure is fatal."""
    hdrs = {"User-Agent": config.USER_AGENT} | (headers or {})
    getter = (session or requests).get
    delay = base_delay
    last: requests.Response | None = None
    for _ in range(tries):
        last = getter(url, params=params, headers=hdrs,
                      timeout=timeout or config.HTTP_TIMEOUT)
        if last.status_code in RETRY_STATUSES:
            sleep(delay)
            delay *= 1.7
            continue
        last.raise_for_status()
        return last
    assert last is not None
    last.raise_for_status()          # exhausted retries → surface the error
    return last


class Throttle:
    """Serialise rate-sensitive hits across threads with a minimum delay."""

    def __init__(self, delay: float | None = None):
        self.delay = config.FULLTEXT_DELAY if delay is None else delay
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            gap = self.delay - (time.time() - self._last)
            if gap > 0:
                time.sleep(gap)
            self._last = time.time()
