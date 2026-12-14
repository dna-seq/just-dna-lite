"""The result every RM17 check prints: n, agreeing, disagreeing, unknown with reasons, and a Wilson 95% interval.

Kept apart from the checks so that one needing no annotation engine (V6) does not import it: the engine runs module
discovery on import.
"""

import math
from dataclasses import dataclass, field
from typing import Optional

WILSON_Z = 1.959963984540054


def wilson_interval(agree: int, n: int) -> tuple[Optional[float], Optional[float]]:
    """The 95% Wilson score interval for agree/n; (None, None) when n is 0."""
    if n == 0:
        return None, None
    p = agree / n
    denom = 1 + WILSON_Z**2 / n
    centre = (p + WILSON_Z**2 / (2 * n)) / denom
    half = WILSON_Z * math.sqrt(p * (1 - p) / n + WILSON_Z**2 / (4 * n * n)) / denom
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


@dataclass
class CheckResult:
    check: str
    module: str
    n: int = 0
    agreeing: int = 0
    disagreeing: int = 0
    not_assessed: dict[str, int] = field(default_factory=dict)
    disagreements: list[dict] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def skip(self, reason: str, count: int = 1) -> None:
        self.not_assessed[reason] = self.not_assessed.get(reason, 0) + count

    def as_dict(self) -> dict:
        low, high = wilson_interval(self.agreeing, self.n)
        return {"check": self.check, "module": self.module, "n": self.n, "agreeing": self.agreeing,
                "disagreeing": self.disagreeing, "unknown": sum(self.not_assessed.values()),
                "not_assessed": self.not_assessed, "wilson_95": [low, high],
                "disagreements": self.disagreements[:50], **self.extra}
