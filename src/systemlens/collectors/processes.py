"""Per-process resource metrics."""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class ProcessMetrics:
    """CPU and memory usage for one process."""

    pid: int
    name: str
    cpu_percent: float
    memory_percent: float


def prime_process_cpu() -> None:
    """Start CPU sampling for accessible processes."""
    for process in psutil.process_iter():
        try:
            process.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue


def collect_processes(limit: int = 5) -> list[ProcessMetrics]:
    """Return the processes using the most CPU, skipping inaccessible ones."""
    processes: list[ProcessMetrics] = []
    for process in psutil.process_iter(
        attrs=["pid", "name", "memory_percent"],
        ad_value=0.0,
    ):
        try:
            info = process.info
            processes.append(
                ProcessMetrics(
                    pid=info["pid"],
                    name=info["name"] or "(unknown)",
                    cpu_percent=process.cpu_percent(interval=None),
                    memory_percent=float(info["memory_percent"] or 0.0),
                )
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return sorted(processes, key=lambda item: item.cpu_percent, reverse=True)[:limit]
