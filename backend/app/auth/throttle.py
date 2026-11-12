"""Throttling of password checks per account and IP address.

Implements NFR-11 (UC-02 A2): after 10 failed logins for one e-mail address from one IP address
within 15 minutes, further attempts for that address from that IP are refused for 15 minutes.
The confirmation password of an account deletion counts towards the same limit (Q-52).

- The key is the normalized e-mail address, whether or not it has an account; otherwise only
  addresses with an account would ever be blocked, which would reveal them (FR-12).
- An attempt is counted as failed before the password is checked (`begin_attempt`), under the
  same lock as the check, so requests sent at the same time cannot all pass the check. A right
  password clears the count (`record_success`). A request that fails for another reason, e.g. a
  database error, stays counted.
- The block starts with the 10th attempt; attempts during the block are not counted and do not
  extend it.
- The state is kept in memory. Rotala runs one API process (Dockerfile; one Render instance),
  so this is enough; the count starts again after a restart or a deploy. The number of tracked
  keys is bounded: expired entries are dropped first, then the least recently used entries that
  are not blocked, so failed logins for other addresses cannot lift a block. Only a table full
  of blocks (10 failed logins each) drops the block that ends first.
"""

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from app.auth.emails import normalize_email

MAX_FAILED_LOGINS = 10  # NFR-11
WINDOW_SECONDS = 15 * 60  # failures counted within 15 minutes
BLOCK_SECONDS = 15 * 60  # then refused for 15 minutes
MAX_TRACKED_KEYS = 10_000

_Key = tuple[str, str]  # (normalized e-mail address, IP address)


@dataclass
class _Entry:
    failures: list[float] = field(default_factory=list)
    blocked_until: float | None = None


class LoginThrottle:
    """Failed password checks per (e-mail address, IP address). Implements NFR-11.

    One instance per process (`create_app`); the clock can be replaced in tests.
    """

    def __init__(
        self, clock: Callable[[], float] = time.monotonic, max_keys: int = MAX_TRACKED_KEYS
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._entries: OrderedDict[_Key, _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def begin_attempt(self, email: str, ip: str) -> int | None:
        """Seconds to wait if blocked; otherwise count the attempt and return None.

        Implements NFR-11. Call it before checking the password and `record_success` after a
        right one. The check and the count happen under one lock, so of several requests sent
        at the same time at most the 10 allowed reach the password check.
        """
        key = (normalize_email(email), ip)
        with self._lock:
            now = self._clock()
            wait = self._retry_after(key, now)
            if wait is None:
                self._count_failure(key, now)
            return wait

    def retry_after(self, email: str, ip: str) -> int | None:
        """Seconds until this address may try again from this IP, or None. Implements NFR-11."""
        with self._lock:
            return self._retry_after((normalize_email(email), ip), self._clock())

    def record_success(self, email: str, ip: str) -> None:
        """A right password clears the count of this address and IP. Implements NFR-11."""
        with self._lock:
            self._entries.pop((normalize_email(email), ip), None)

    def tracked_keys(self) -> int:
        """The number of tracked keys, bounded by `max_keys` (NFR-11); for tests."""
        with self._lock:
            return len(self._entries)

    def _retry_after(self, key: _Key, now: float) -> int | None:
        entry = self._entries.get(key)
        if entry is None or entry.blocked_until is None:
            return None
        remaining = entry.blocked_until - now
        if remaining <= 0:
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return math.ceil(remaining)

    def _count_failure(self, key: _Key, now: float) -> None:
        """Count a failure of an address that is not blocked; the 10th starts a block."""
        entry = self._entries.setdefault(key, _Entry())
        self._entries.move_to_end(key)
        entry.failures = [t for t in entry.failures if now - t < WINDOW_SECONDS]
        entry.failures.append(now)
        if len(entry.failures) >= MAX_FAILED_LOGINS:
            entry.blocked_until = now + BLOCK_SECONDS
            entry.failures.clear()
        self._limit_size(now, keep=key)

    def _limit_size(self, now: float, keep: _Key) -> None:
        """Keep at most `max_keys` entries without lifting blocks early. Implements NFR-11.

        Drops expired entries, then the least recently used entries that are not blocked,
        other than `keep` (the key just recorded, so that a table full of blocks still counts
        new addresses). Only when blocks are all that is left does the block that ends first go.
        """
        if len(self._entries) <= self._max_keys:
            return
        expired = [key for key, entry in self._entries.items() if not self._is_live(entry, now)]
        for key in expired:
            del self._entries[key]
        if len(self._entries) > self._max_keys:
            unblocked = [
                key
                for key, entry in self._entries.items()  # least recently used first
                if key != keep and not self._is_blocked(entry, now)
            ]
            for key in unblocked[: len(self._entries) - self._max_keys]:
                del self._entries[key]
        while len(self._entries) > self._max_keys:
            ending_first = min(
                (key for key in self._entries if key != keep),
                key=lambda key: self._entries[key].blocked_until or now,
            )
            del self._entries[ending_first]

    @staticmethod
    def _is_blocked(entry: _Entry, now: float) -> bool:
        return entry.blocked_until is not None and entry.blocked_until > now

    @staticmethod
    def _is_live(entry: _Entry, now: float) -> bool:
        if entry.blocked_until is not None:
            return entry.blocked_until > now
        return any(now - t < WINDOW_SECONDS for t in entry.failures)
