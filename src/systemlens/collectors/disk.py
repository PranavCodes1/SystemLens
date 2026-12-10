"""Disk capacity and throughput metrics."""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class DiskMetrics:
    """Root filesystem capacity and system-wide disk throughput."""

    total_bytes: int
    used_bytes: int
    free_bytes: int
    usage_percent: float
    read_bytes_per_second: float
    write_bytes_per_second: float


def collect_disk(read_rate: float = 0.0, write_rate: float = 0.0) -> DiskMetrics:
    """Collect root filesystem capacity and supplied I/O rates."""
    usage = psutil.disk_usage("/")
    return DiskMetrics(
        total_bytes=usage.total,
        used_bytes=usage.used,
        free_bytes=usage.free,
        usage_percent=usage.percent,
        read_bytes_per_second=read_rate,
        write_bytes_per_second=write_rate,
    )
