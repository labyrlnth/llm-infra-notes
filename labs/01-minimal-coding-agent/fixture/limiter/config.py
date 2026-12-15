from dataclasses import dataclass
import re

_SPEC_RE = re.compile(
    r"^\s*(?P<count>\d+(?:\.\d+)?)\s*/\s*(?P<unit>[sm])\s*(?:burst=(?P<burst>\d+(?:\.\d+)?))?\s*$"
)


@dataclass(frozen=True)
class RateLimitConfig:
    rate_per_sec: float
    burst: float
    cost_per_request: float = 1.0

    def __post_init__(self) -> None:
        if self.rate_per_sec <= 0:
            raise ValueError("rate_per_sec must be > 0")
        if self.burst <= 0:
            raise ValueError("burst must be > 0")
        if self.cost_per_request <= 0:
            raise ValueError("cost_per_request must be > 0")


def parse_rate_spec(spec: str) -> RateLimitConfig:
    """Parse specs like '10/s burst=5' or '60/m burst=2'."""
    match = _SPEC_RE.match(spec)
    if not match:
        raise ValueError(f"Invalid rate spec: {spec!r}")

    count = float(match.group("count"))
    unit = match.group("unit")
    burst_raw = match.group("burst")
    burst = float(burst_raw) if burst_raw is not None else count

    if unit == "s":
        rate_per_sec = count
    elif unit == "m":
        # BUG: multiplies by 60 instead of dividing by 60.
        rate_per_sec = count * 60.0
    else:
        raise ValueError(f"Unsupported unit: {unit!r}")

    return RateLimitConfig(rate_per_sec=rate_per_sec, burst=burst)
