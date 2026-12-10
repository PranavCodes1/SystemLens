"""Collect and combine a point-in-time system snapshot."""

from dataclasses import dataclass
import platform
import socket
import time

import psutil

from systemlens.collectors.cpu import CpuMetrics, collect_cpu
from systemlens.collectors.disk import DiskMetrics, collect_disk
from systemlens.collectors.memory import MemoryMetrics, collect_memory
from systemlens.collectors.network import NetworkMetrics, collect_network
from systemlens.collectors.processes import ProcessMetrics, collect_processes, prime_process_cpu


@dataclass(frozen=True)
class SystemSnapshot:
    """A point-in-time view of key system resources."""

    hostname: str
    operating_system: str
    uptime_seconds: float
    cpu: CpuMetrics
    memory: MemoryMetrics
    disk: DiskMetrics
    network: NetworkMetrics
    processes: list[ProcessMetrics]


class SystemCollector:
    """Track counters between samples and build system snapshots."""

    def __init__(self) -> None:
        self._previous_time = time.monotonic()
        self._previous_disk = psutil.disk_io_counters()
        self._previous_network = psutil.net_io_counters()
        # psutil reports CPU usage as a delta, so prime its first sample.
        psutil.cpu_percent(interval=None)
        prime_process_cpu()

    def collect(self) -> SystemSnapshot:
        """Collect a snapshot, including disk and network rates since last call."""
        now = time.monotonic()
        elapsed = max(now - self._previous_time, 0.001)
        disk_counters = psutil.disk_io_counters()
        network_counters = psutil.net_io_counters()

        read_rate = self._rate(
            disk_counters.read_bytes if disk_counters else 0,
            self._previous_disk.read_bytes if self._previous_disk else 0,
            elapsed,
        )
        write_rate = self._rate(
            disk_counters.write_bytes if disk_counters else 0,
            self._previous_disk.write_bytes if self._previous_disk else 0,
            elapsed,
        )
        receive_rate = self._rate(
            network_counters.bytes_recv if network_counters else 0,
            self._previous_network.bytes_recv if self._previous_network else 0,
            elapsed,
        )
        send_rate = self._rate(
            network_counters.bytes_sent if network_counters else 0,
            self._previous_network.bytes_sent if self._previous_network else 0,
            elapsed,
        )

        self._previous_time = now
        self._previous_disk = disk_counters
        self._previous_network = network_counters

        return SystemSnapshot(
            hostname=socket.gethostname(),
            operating_system=platform.platform(),
            uptime_seconds=max(time.time() - psutil.boot_time(), 0.0),
            cpu=collect_cpu(),
            memory=collect_memory(),
            disk=collect_disk(read_rate, write_rate),
            network=collect_network(receive_rate, send_rate),
            processes=collect_processes(),
        )

    @staticmethod
    def _rate(current: int, previous: int, elapsed: float) -> float:
        """Convert a monotonically increasing byte counter into bytes/second."""
        return max(current - previous, 0) / elapsed
