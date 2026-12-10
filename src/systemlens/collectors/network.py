"""Network throughput metrics."""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class NetworkMetrics:
    """System-wide network throughput."""

    received_bytes_per_second: float
    sent_bytes_per_second: float


def collect_network(receive_rate: float = 0.0, send_rate: float = 0.0) -> NetworkMetrics:
    """Create network metrics from rates calculated by the aggregator."""
    return NetworkMetrics(
        received_bytes_per_second=receive_rate,
        sent_bytes_per_second=send_rate,
    )
