"""CPU metrics."""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class CpuMetrics:
    """Current processor utilization and hardware details."""

    usage_percent: float
    logical_cores: int
    frequency_mhz: float | None


def collect_cpu() -> CpuMetrics:
    """Collect current CPU utilization."""
    frequency = psutil.cpu_freq()
    return CpuMetrics(
        usage_percent=psutil.cpu_percent(interval=None),
        logical_cores=psutil.cpu_count(logical=True) or 0,
        frequency_mhz=frequency.current if frequency else None,
    )
