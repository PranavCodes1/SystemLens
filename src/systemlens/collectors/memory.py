"""Memory metrics."""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class MemoryMetrics:
    """Physical and swap memory usage."""

    total_bytes: int
    used_bytes: int
    available_bytes: int
    usage_percent: float
    swap_total_bytes: int
    swap_used_bytes: int
    swap_percent: float


def collect_memory() -> MemoryMetrics:
    """Collect current physical memory and swap usage."""
    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return MemoryMetrics(
        total_bytes=memory.total,
        used_bytes=memory.used,
        available_bytes=memory.available,
        usage_percent=memory.percent,
        swap_total_bytes=swap.total,
        swap_used_bytes=swap.used,
        swap_percent=swap.percent,
    )
