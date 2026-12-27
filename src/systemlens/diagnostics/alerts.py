"""Transient threshold alerts for sustained resource pressure."""

from dataclasses import dataclass

from systemlens.collectors.system import SystemSnapshot


@dataclass(frozen=True)
class Alert:
    """An active local warning derived from recent metric samples."""

    key: str
    title: str
    value_percent: float
    threshold_percent: float
    duration_seconds: float


class AlertEngine:
    """Raise warnings only after a metric exceeds its limit repeatedly."""

    REQUIRED_SAMPLES = 3
    THRESHOLDS = {
        "cpu": ("High CPU usage", 85.0),
        "memory": ("High memory usage", 90.0),
        "swap": ("High swap usage", 80.0),
        "disk": ("Root disk nearly full", 90.0),
    }

    def __init__(
        self,
        interval: float = 2.0,
        thresholds: dict[str, float] | None = None,
        required_samples: int = REQUIRED_SAMPLES,
    ) -> None:
        if interval <= 0:
            raise ValueError("interval must be greater than zero")
        if required_samples < 1:
            raise ValueError("required_samples must be at least 1")
        self.interval = interval
        self.required_samples = required_samples
        self.thresholds: dict[str, tuple[str, float]] = {}
        for key, (title, default_limit) in self.THRESHOLDS.items():
            limit = default_limit
            if thresholds and key in thresholds:
                limit = float(thresholds[key])
                if not 0 < limit <= 100:
                    raise ValueError(f"threshold for {key} must be between 0 and 100")
            self.thresholds[key] = (title, limit)
        self._streaks = {key: 0 for key in self.thresholds}

    def evaluate(self, snapshot: SystemSnapshot) -> list[Alert]:
        """Return warnings for limits exceeded in consecutive samples."""
        values = {
            "cpu": snapshot.cpu.usage_percent,
            "memory": snapshot.memory.usage_percent,
            "swap": snapshot.memory.swap_percent,
            "disk": snapshot.disk.usage_percent,
        }
        alerts: list[Alert] = []
        for key, (title, threshold) in self.thresholds.items():
            value = values[key]
            if value >= threshold:
                self._streaks[key] += 1
            else:
                self._streaks[key] = 0

            if self._streaks[key] >= self.required_samples:
                alerts.append(
                    Alert(
                        key=key,
                        title=title,
                        value_percent=value,
                        threshold_percent=threshold,
                        duration_seconds=(self._streaks[key] - 1) * self.interval,
                    )
                )
        return alerts
