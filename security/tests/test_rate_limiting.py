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
