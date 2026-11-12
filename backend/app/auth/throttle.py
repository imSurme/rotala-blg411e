"""Login throttling per account and IP address.

Implements NFR-11 (UC-02 A2): after 10 failed logins for one e-mail address from one IP address
within 15 minutes, further attempts for that address from that IP are refused for 15 minutes.

- The key is the normalized e-mail address, whether or not it has an account; otherwise only
  addresses with an account would ever be blocked, which would reveal them (FR-12).
- The block starts with the 10th failure; attempts during the block do not extend it, and a
  successful login clears the count.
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


@dataclass
class _Entry:
    failures: list[float] = field(default_factory=list)
    blocked_until: float | None = None


class LoginThrottle:
    """Failed logins per (e-mail address, IP address), with an injectable clock."""

    def __init__(
        self, clock: Callable[[], float] = time.monotonic, max_keys: int = MAX_TRACKED_KEYS
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._entries: OrderedDict[tuple[str, str], _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def retry_after(self, email: str, ip: str) -> int | None:
        """Seconds until this address may log in again from this IP, or None if it may now."""
        key = (normalize_email(email), ip)
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or entry.blocked_until is None:
                return None
            remaining = entry.blocked_until - self._clock()
            if remaining <= 0:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return math.ceil(remaining)

    def record_failure(self, email: str, ip: str) -> None:
        """Count a failed login; the 10th failure within 15 minutes starts a block."""
        key = (normalize_email(email), ip)
        now = self._clock()
        with self._lock:
            entry = self._entries.setdefault(key, _Entry())
            self._entries.move_to_end(key)
            if entry.blocked_until is not None and entry.blocked_until > now:
                return  # attempts during a block do not extend it
            entry.blocked_until = None
            entry.failures = [t for t in entry.failures if now - t < WINDOW_SECONDS]
            entry.failures.append(now)
            if len(entry.failures) >= MAX_FAILED_LOGINS:
                entry.blocked_until = now + BLOCK_SECONDS
                entry.failures.clear()
            self._limit_size(now, keep=key)

    def record_success(self, email: str, ip: str) -> None:
        """A successful login clears the count of this address and IP."""
        with self._lock:
            self._entries.pop((normalize_email(email), ip), None)

    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._entries)

    def _limit_size(self, now: float, keep: tuple[str, str]) -> None:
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
