"""Pack-owned round measurements recorded at decision boundaries."""
from dataclasses import dataclass

from quorum.core.contracts import Record


@dataclass(frozen=True, kw_only=True)
class RoundMetric(Record):
    key: str
    label: str
    units: str
    description: str
    explanation: str
    value: int | float | None = None
    expected_low: int | float | None = None
    expected_high: int | float | None = None
    participant: str | None = None
    missing_reason: str | None = None
    metric_version: str = "1"

    def __post_init__(self) -> None:
        super().__post_init__()
        if not all(s.strip() for s in (self.key, self.label, self.units, self.description, self.explanation, self.metric_version)):
            raise ValueError("Round metrics require identity, units and explanations")
        if (self.value is None) != bool(self.missing_reason):
            raise ValueError("Provide a measured value or a missing reason")
        if (self.expected_low is None) != (self.expected_high is None):
            raise ValueError("Expected ranges require both bounds")
        if self.expected_low is not None and self.expected_high is not None and self.expected_low > self.expected_high:
            raise ValueError("Expected range is reversed")


@dataclass(frozen=True, kw_only=True)
class RoundMetrics(Record):
    round_index: int
    samples: tuple[RoundMetric, ...]

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.round_index < 0 or len(self.samples) > 1000 or len({m.key for m in self.samples}) != len(self.samples):
            raise ValueError("Round metrics require a nonnegative round and at most 1000 unique keys")
