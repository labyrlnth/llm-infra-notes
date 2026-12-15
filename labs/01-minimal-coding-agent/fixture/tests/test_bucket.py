import unittest

from limiter import RateLimitConfig, TokenBucket, parse_rate_spec


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TokenBucketTests(unittest.TestCase):
    def test_initial_burst_allowed(self) -> None:
        clock = FakeClock(0.0)
        bucket = TokenBucket(RateLimitConfig(rate_per_sec=1.0, burst=3.0), now_fn=clock)

        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())

    def test_refill_over_time(self) -> None:
        clock = FakeClock(0.0)
        bucket = TokenBucket(RateLimitConfig(rate_per_sec=2.0, burst=4.0), now_fn=clock)

        for _ in range(4):
            self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())

        clock.advance(1.5)  # +3 tokens (< burst 4)
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())

    def test_retry_after_when_empty(self) -> None:
        clock = FakeClock(0.0)
        bucket = TokenBucket(RateLimitConfig(rate_per_sec=2.0, burst=2.0), now_fn=clock)

        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertAlmostEqual(bucket.retry_after(), 0.5)

        clock.advance(0.5)
        self.assertAlmostEqual(bucket.retry_after(), 0.0)
        self.assertTrue(bucket.allow())

    def test_refill_capped_at_burst(self) -> None:
        clock = FakeClock(0.0)
        bucket = TokenBucket(RateLimitConfig(rate_per_sec=10.0, burst=5.0), now_fn=clock)

        clock.advance(100.0)  # Should cap at burst=5, not accumulate 1005 tokens
        for _ in range(5):
            self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())

    def test_clock_skew_backwards_does_not_drain_tokens(self) -> None:
        clock = FakeClock(10.0)
        bucket = TokenBucket(RateLimitConfig(rate_per_sec=2.0, burst=5.0), now_fn=clock)

        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())  # 2 tokens left

        clock.now = 5.0  # Backwards clock jump
        self.assertTrue(bucket.allow())  # 1 token left
        self.assertTrue(bucket.allow())  # 0 tokens left
        self.assertFalse(bucket.allow())

    def test_parse_per_minute_spec(self) -> None:
        cfg = parse_rate_spec("60/m burst=2")
        self.assertAlmostEqual(cfg.rate_per_sec, 1.0)
        self.assertAlmostEqual(cfg.burst, 2.0)

        clock = FakeClock(0.0)
        bucket = TokenBucket.from_spec("60/m burst=2", now_fn=clock)
        self.assertTrue(bucket.allow())
        self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())

        clock.advance(1.0)
        self.assertTrue(bucket.allow())
        self.assertFalse(bucket.allow())


if __name__ == "__main__":
    unittest.main()
