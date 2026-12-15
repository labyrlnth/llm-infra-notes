import time
from typing import Callable

from .config import RateLimitConfig, parse_rate_spec


class TokenBucket:
    def __init__(
        self,
        config: RateLimitConfig,
        now_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.now_fn = now_fn
        self.tokens = float(config.burst)
        self.last_refill = float(now_fn())

    @classmethod
    def from_spec(
        cls,
        spec: str,
        now_fn: Callable[[], float] = time.monotonic,
    ) -> "TokenBucket":
        return cls(config=parse_rate_spec(spec), now_fn=now_fn)

    def _refill(self) -> None:
        now = float(self.now_fn())
        # BUG 1: does not guard against backwards clock skew (now < self.last_refill).
        # BUG 2: does not clamp tokens to self.config.burst.
        elapsed = now - self.last_refill
        self.tokens = self.tokens + elapsed * self.config.rate_per_sec
        self.last_refill = now

    def allow(self, cost: float | None = None) -> bool:
        amount = self.config.cost_per_request if cost is None else float(cost)
        if amount <= 0:
            raise ValueError("cost must be > 0")
        self._refill()
        if self.tokens >= amount:
            self.tokens -= amount
            return True
        return False

    def retry_after(self, cost: float | None = None) -> float:
        amount = self.config.cost_per_request if cost is None else float(cost)
        if amount <= 0:
            raise ValueError("cost must be > 0")
        self._refill()
        if self.tokens >= amount:
            return 0.0
        deficit = amount - self.tokens
        return deficit / self.config.rate_per_sec
