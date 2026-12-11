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

    def __init__(self, interval: float = 2.0) -> None:
        if interval <= 0:
            raise ValueError("interval must be greater than zero")
        self.interval = interval
        self._streaks = {key: 0 for key in self.THRESHOLDS}

    def evaluate(self, snapshot: SystemSnapshot) -> list[Alert]:
        """Return warnings for limits exceeded in three consecutive samples."""
        values = {
            "cpu": snapshot.cpu.usage_percent,
            "memory": snapshot.memory.usage_percent,
            "swap": snapshot.memory.swap_percent,
            "disk": snapshot.disk.usage_percent,
        }
        alerts: list[Alert] = []
        for key, (title, threshold) in self.THRESHOLDS.items():
            value = values[key]
            if value >= threshold:
                self._streaks[key] += 1
            else:
                self._streaks[key] = 0

            if self._streaks[key] >= self.REQUIRED_SAMPLES:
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
