"""Explain recent resource changes using only local metric history."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class DiagnosticFinding:
    """An observation with the measurements that support it."""

    key: str
    title: str
    evidence: str


@dataclass(frozen=True)
class DiagnosticReport:
    """Summary of recent changes compared with a local baseline."""

    ready: bool
    summary: str
    baseline_samples: int
    recent_samples: int
    findings: list[DiagnosticFinding]


def analyze_samples(samples: list[dict[str, float | str]]) -> DiagnosticReport:
    """Compare the latest five minutes with the preceding twenty-five."""
    parsed = [(_parse_time(str(row["captured_at"])), row) for row in samples]
    parsed.sort(key=lambda item: item[0])
    if not parsed:
        return _not_ready(0, 0)

    end = parsed[-1][0] + timedelta(minutes=1)
    recent_start = end - timedelta(minutes=5)
    baseline_start = end - timedelta(minutes=30)
    baseline = [row for stamp, row in parsed if baseline_start <= stamp < recent_start]
    recent = [row for stamp, row in parsed if recent_start <= stamp < end]

    if len(baseline) < 15 or len(recent) < 3:
        return _not_ready(len(baseline), len(recent))

    findings: list[DiagnosticFinding] = []
    cpu_base = _average(baseline, "cpu_percent")
    cpu_recent = _average(recent, "cpu_percent")
    if cpu_recent >= 50 and cpu_recent - cpu_base >= 15:
        findings.append(
            DiagnosticFinding(
                "cpu",
                "CPU use rose",
                f"Recent five-minute average: {cpu_recent:.1f}%; "
                f"previous 25-minute average: {cpu_base:.1f}%.",
            )
        )

    memory_base = _average(baseline, "memory_percent")
    memory_recent = _average(recent, "memory_percent")
    swap_base = _average(baseline, "swap_percent")
    swap_recent = _average(recent, "swap_percent")
    memory_rising = memory_recent >= 75 and memory_recent - memory_base >= 8
    swap_rising = swap_recent >= 5 and swap_recent - swap_base >= 3
    if memory_rising and swap_rising:
        findings.append(
            DiagnosticFinding(
                "memory_swap",
                "Memory use and swap rose together",
                f"Memory averaged {memory_recent:.1f}% (up from {memory_base:.1f}%); "
                f"swap averaged {swap_recent:.1f}% (up from {swap_base:.1f}%). "
                "This is consistent with memory pressure, but does not identify a cause.",
            )
        )
    else:
        if memory_rising:
            findings.append(
                DiagnosticFinding(
                    "memory",
                    "Memory use rose",
                    f"Recent average: {memory_recent:.1f}%; "
                    f"previous average: {memory_base:.1f}%.",
                )
            )
        if swap_rising:
            findings.append(
                DiagnosticFinding(
                    "swap",
                    "Swap use rose",
                    f"Recent average: {swap_recent:.1f}%; "
                    f"previous average: {swap_base:.1f}%.",
                )
            )

    disk_base = _average(baseline, "disk_read_bytes_per_second") + _average(
        baseline, "disk_write_bytes_per_second"
    )
    disk_recent = _average(recent, "disk_read_bytes_per_second") + _average(
        recent, "disk_write_bytes_per_second"
    )
    if disk_recent >= 5 * 1024 * 1024 and disk_recent >= max(disk_base * 2.5, 2 * 1024 * 1024):
        findings.append(
            DiagnosticFinding(
                "disk_io",
                "Disk activity increased",
                f"Recent read and write throughput averaged {_format_rate(disk_recent)}; "
                f"previous average was {_format_rate(disk_base)}.",
            )
        )

    network_base = _average(baseline, "network_received_bytes_per_second") + _average(
        baseline, "network_sent_bytes_per_second"
    )
    network_recent = _average(recent, "network_received_bytes_per_second") + _average(
        recent, "network_sent_bytes_per_second"
    )
    if network_recent >= 5 * 1024 * 1024 and network_recent >= max(
        network_base * 2.5, 2 * 1024 * 1024
    ):
        findings.append(
            DiagnosticFinding(
                "network",
                "Network activity increased",
                f"Recent receive and send throughput averaged {_format_rate(network_recent)}; "
                f"previous average was {_format_rate(network_base)}.",
            )
        )

    if not findings:
        summary = "No large sustained resource changes were detected in the latest five minutes."
    elif len(findings) > 1:
        summary = (
            "Several resource signals changed in the same window. "
            "This shows timing, not proof of cause."
        )
    else:
        summary = "A resource changed relative to its recent baseline. See the measurements below."
    return DiagnosticReport(True, summary, len(baseline), len(recent), findings)


def _not_ready(baseline_count: int, recent_count: int) -> DiagnosticReport:
    return DiagnosticReport(
        False,
        "Collect at least 30 minutes of local history to compare recent trends.",
        baseline_count,
        recent_count,
        [],
    )


def _parse_time(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _average(rows: list[dict[str, float | str]], key: str) -> float:
    return sum(float(row.get(key, 0.0)) for row in rows) / len(rows)


def _format_rate(value: float) -> str:
    return f"{value / (1024 * 1024):.1f} MiB/s"
