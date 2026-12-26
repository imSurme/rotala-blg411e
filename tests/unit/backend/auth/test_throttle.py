"""Login throttling per account and IP address, with a fake clock (WBS-2.2; NFR-11)."""

import pytest

from app.auth.throttle import BLOCK_SECONDS, MAX_FAILED_LOGINS, WINDOW_SECONDS, LoginThrottle

EMAIL = "elena@example.com"
IP = "203.0.113.7"
OTHER_IP = "198.51.100.9"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make(max_keys: int = 10_000) -> tuple[LoginThrottle, Clock]:
    clock = Clock()
    return LoginThrottle(clock=clock, max_keys=max_keys), clock


def fail(throttle: LoginThrottle, times: int, email: str = EMAIL, ip: str = IP) -> None:
    for _ in range(times):
        throttle.begin_attempt(email, ip)


def test_the_limits_are_those_of_nfr_11() -> None:
    assert (MAX_FAILED_LOGINS, WINDOW_SECONDS, BLOCK_SECONDS) == (10, 15 * 60, 15 * 60)


def test_nine_failures_do_not_block() -> None:
    throttle, _ = make()
    fail(throttle, 9)

    assert throttle.retry_after(EMAIL, IP) is None


def test_ten_failures_block_the_next_attempt_for_15_minutes() -> None:
    throttle, _ = make()
    fail(throttle, 10)

    assert throttle.retry_after(EMAIL, IP) == 900


@pytest.mark.parametrize(("failures", "wait"), [(9, None), (10, 900), (11, 900)])
def test_the_10th_failure_blocks_the_next_attempt(failures: int, wait: int | None) -> None:
    # Three points around the limit.
    throttle, _ = make()
    fail(throttle, failures)

    assert throttle.retry_after(EMAIL, IP) == wait


def test_the_block_ends_after_15_minutes() -> None:
    throttle, clock = make()
    fail(throttle, 10)

    clock.advance(899.5)
    assert throttle.retry_after(EMAIL, IP) == 1
    clock.advance(0.5)
    assert throttle.retry_after(EMAIL, IP) is None


def test_failures_older_than_15_minutes_do_not_count() -> None:
    throttle, clock = make()
    fail(throttle, 5)
    clock.advance(600)
    fail(throttle, 4)
    clock.advance(301)  # the first five are now older than 15 minutes

    fail(throttle, 1)

    assert throttle.retry_after(EMAIL, IP) is None


def test_the_same_account_from_another_ip_is_not_blocked() -> None:
    throttle, _ = make()
    fail(throttle, 10)

    assert throttle.retry_after(EMAIL, OTHER_IP) is None


def test_another_account_from_the_same_ip_is_not_blocked() -> None:
    throttle, _ = make()
    fail(throttle, 10)

    assert throttle.retry_after("caner@example.com", IP) is None


def test_the_key_uses_the_lower_case_email() -> None:
    throttle, _ = make()
    fail(throttle, 10, email=" Elena@Example.COM")

    assert throttle.retry_after(EMAIL, IP) == 900


def test_a_success_clears_the_failures() -> None:
    throttle, _ = make()
    fail(throttle, 9)
    throttle.record_success(EMAIL, IP)
    fail(throttle, 9)

    assert throttle.retry_after(EMAIL, IP) is None


def test_attempts_during_a_block_do_not_extend_it() -> None:
    throttle, clock = make()
    fail(throttle, 10)
    clock.advance(600)
    fail(throttle, 5)

    assert throttle.retry_after(EMAIL, IP) == 300


def test_begin_attempt_counts_the_attempt_before_the_password_is_checked() -> None:
    # Twenty requests at the same time: all ask before any password check has finished.
    throttle, _ = make()

    waits = [throttle.begin_attempt(EMAIL, IP) for _ in range(20)]

    assert waits == [None] * 10 + [BLOCK_SECONDS] * 10


def test_a_success_after_begin_attempt_clears_the_count() -> None:
    throttle, _ = make()
    for _ in range(9):
        throttle.begin_attempt(EMAIL, IP)
    throttle.record_success(EMAIL, IP)

    waits = [throttle.begin_attempt(EMAIL, IP) for _ in range(10)]

    assert waits == [None] * 10


def test_begin_attempt_during_a_block_does_not_extend_it() -> None:
    throttle, clock = make()
    fail(throttle, 10)
    clock.advance(600)

    assert throttle.begin_attempt(EMAIL, IP) == 300
    assert throttle.retry_after(EMAIL, IP) == 300


def test_memory_stays_bounded() -> None:
    throttle, _ = make(max_keys=100)

    for number in range(1000):
        throttle.begin_attempt(f"user{number}@example.com", IP)

    assert throttle.tracked_keys() <= 100


def test_expired_entries_are_dropped_before_live_ones() -> None:
    throttle, clock = make(max_keys=2)
    fail(throttle, 10, email="expired@example.com")  # blocked until 1900
    clock.advance(100)
    throttle.begin_attempt(EMAIL, IP)  # live until 2000, one failure
    clock.advance(700)
    throttle.retry_after("expired@example.com", IP)  # now used more recently than EMAIL
    clock.advance(150)  # 1950: the block has ended, EMAIL's failure still counts

    throttle.begin_attempt("new@example.com", IP)  # three keys for two places
    fail(throttle, 9)

    assert throttle.retry_after(EMAIL, IP) == BLOCK_SECONDS  # its first failure was kept


def test_failures_for_other_addresses_do_not_remove_a_block() -> None:
    throttle, _ = make(max_keys=100)
    fail(throttle, 10)

    for number in range(100):
        throttle.begin_attempt(f"fake{number}@example.com", IP)

    assert throttle.retry_after(EMAIL, IP) == BLOCK_SECONDS
    assert throttle.tracked_keys() <= 100


def test_when_only_blocks_are_left_the_one_ending_first_is_dropped() -> None:
    throttle, clock = make(max_keys=2)
    fail(throttle, 10, email="first@example.com")  # blocked until 1900
    clock.advance(10)
    fail(throttle, 10, email="second@example.com")  # blocked until 1910
    clock.advance(10)
    throttle.retry_after("first@example.com", IP)  # "first" is now the most recently used

    throttle.begin_attempt(EMAIL, IP)

    assert throttle.retry_after("first@example.com", IP) is None
    assert throttle.retry_after("second@example.com", IP) == BLOCK_SECONDS - 10
    assert throttle.tracked_keys() == 2


def test_a_full_table_of_blocks_still_counts_a_new_address() -> None:
    throttle, _ = make(max_keys=2)
    fail(throttle, 10, email="first@example.com")
    fail(throttle, 10, email="second@example.com")

    fail(throttle, 10)

    assert throttle.retry_after(EMAIL, IP) == BLOCK_SECONDS
