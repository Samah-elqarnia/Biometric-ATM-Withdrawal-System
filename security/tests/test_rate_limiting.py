import pytest

from security.errors import RateLimitError
from security.rate_limiting.limiter import RateLimiter


def test_attempts_are_counted_per_key():
    limiter = RateLimiter(limit=2, window_seconds=10, clock=lambda: 0.0)
    limiter.hit("user:a")
    limiter.hit("user:a")
    assert limiter.attempts("user:a") == 2
    with pytest.raises(RateLimitError):
        limiter.hit("user:a")
    limiter.hit("user:b")


def test_window_expiry_reopens_the_budget():
    clock = [0.0]
    limiter = RateLimiter(limit=1, window_seconds=10, clock=lambda: clock[0])
    limiter.hit("ip:1")
    with pytest.raises(RateLimitError):
        limiter.hit("ip:1")
    clock[0] = 11.0
    assert limiter.attempts("ip:1") == 0
    limiter.hit("ip:1")


def test_reset_clears_one_key_or_all():
    limiter = RateLimiter(limit=1, window_seconds=10, clock=lambda: 0.0)
    limiter.hit("a")
    limiter.hit("b")
    limiter.reset("a")
    limiter.hit("a")
    limiter.reset()
    limiter.hit("a")
    limiter.hit("b")


def test_check_does_not_count_and_errors_carry_retry_after():
    clock = [100.0]
    limiter = RateLimiter(limit=2, window_seconds=60, clock=lambda: clock[0])
    for _ in range(10):
        limiter.check("ip:1")  # checking is free (E3-3)
    assert limiter.attempts("ip:1") == 0
    assert limiter.retry_after("ip:1") == 0
    limiter.hit("ip:1")
    limiter.hit("ip:1")
    clock[0] += 15
    with pytest.raises(RateLimitError) as blocked:
        limiter.check("ip:1")
    assert blocked.value.retry_after == 45
    assert "45 seconds" in blocked.value.message
    with pytest.raises(RateLimitError) as exceeded:
        limiter.hit("ip:1")
    assert exceeded.value.retry_after == 45
    clock[0] += 45
    limiter.check("ip:1")


def test_refund_gives_back_one_unit_without_going_below_zero():
    clock = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=10, clock=lambda: clock[0])
    limiter.refund("unknown")  # no effect, no error
    assert limiter.attempts("unknown") == 0
    limiter.hit("ip:1")
    limiter.hit("ip:1")
    limiter.refund("ip:1")
    assert limiter.attempts("ip:1") == 1
    limiter.refund("ip:1")
    limiter.refund("ip:1")  # never below 0
    assert limiter.attempts("ip:1") == 0
    limiter.hit("ip:1")
    limiter.hit("ip:1")
    with pytest.raises(RateLimitError):
        limiter.hit("ip:1")
    # Refunding keeps the window start: it never extends nor clears the window.
    clock[0] = 5.0
    limiter.refund("ip:1")
    assert limiter.attempts("ip:1") == 2
    assert limiter.retry_after("ip:1") == 5
    clock[0] = 10.0  # expired window: refund has no effect
    limiter.refund("ip:1")
    assert limiter.attempts("ip:1") == 0
    limiter.hit("ip:1")
    assert limiter.attempts("ip:1") == 1


def test_refund_is_tied_to_the_window_that_reserved_the_unit():
    clock = [0.0]
    limiter = RateLimiter(limit=10, window_seconds=10, clock=lambda: clock[0])
    old_window = limiter.hit("ip:1")
    assert old_window == 0.0
    clock[0] = 12.0  # the window that reserved the unit is over
    for _ in range(5):
        new_window = limiter.hit("ip:1")
    assert new_window == 12.0
    limiter.refund("ip:1", old_window)
    assert limiter.attempts("ip:1") == 5  # a stale refund never touches the new window
    limiter.refund("ip:1", new_window)
    assert limiter.attempts("ip:1") == 4
    limiter.refund("ip:1")  # without a window: unchanged behaviour
    assert limiter.attempts("ip:1") == 3
