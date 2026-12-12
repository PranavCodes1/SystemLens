"""Command-line interface for SystemLens."""

import argparse
import sys
import time

from systemlens.collectors import SystemCollector, SystemSnapshot
from systemlens.diagnostics import (
    Alert,
    AlertEngine,
    DiagnosticReport,
    analyze_samples,
)
from systemlens.storage import HistoryStore, HistorySummary


def _format_bytes(value: float) -> str:
    """Format a byte count using binary units."""
    amount = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:.1f} {unit}"
        amount /= 1024
    return f"{amount:.1f} TiB"


def _format_duration(seconds: float) -> str:
    """Format uptime as days, hours, and minutes."""
    minutes = int(seconds // 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days}d {hours}h {minutes}m"
    return f"{hours}h {minutes}m"


def _render(snapshot: SystemSnapshot, alerts: list[Alert] | None = None) -> str:
    """Render a snapshot as a readable terminal report."""
    cpu = snapshot.cpu
    memory = snapshot.memory
    disk = snapshot.disk
    network = snapshot.network

    lines = [
        f"SystemLens — {snapshot.hostname}",
        f"{snapshot.operating_system} | Uptime: {_format_duration(snapshot.uptime_seconds)}",
        "",
        "SYSTEM",
        f"  CPU       {cpu.usage_percent:5.1f}%  ({cpu.logical_cores} logical cores)",
        f"  Memory    {memory.usage_percent:5.1f}%  "
        f"{_format_bytes(memory.used_bytes)} / {_format_bytes(memory.total_bytes)} "
        f"(available {_format_bytes(memory.available_bytes)})",
        f"  Swap      {memory.swap_percent:5.1f}%  "
        f"{_format_bytes(memory.swap_used_bytes)} / {_format_bytes(memory.swap_total_bytes)}",
        f"  Disk /    {disk.usage_percent:5.1f}%  "
        f"{_format_bytes(disk.used_bytes)} / {_format_bytes(disk.total_bytes)} "
        f"({_format_bytes(disk.free_bytes)} free)",
        f"  Disk I/O  read {_format_bytes(disk.read_bytes_per_second)}/s  "
        f"write {_format_bytes(disk.write_bytes_per_second)}/s",
        f"  Network   ↓ {_format_bytes(network.received_bytes_per_second)}/s  "
        f"↑ {_format_bytes(network.sent_bytes_per_second)}/s",
        "",
        "TOP PROCESSES BY CPU",
        f"  {'PID':>7}  {'CPU':>6}  {'MEM':>6}  NAME",
    ]
    if snapshot.processes:
        for process in snapshot.processes:
            lines.append(
                f"  {process.pid:>7}  {process.cpu_percent:5.1f}%  "
                f"{process.memory_percent:5.1f}%  {process.name}"
            )
    else:
        lines.append("  No process information available.")
    if alerts:
        lines.extend(["", "ACTIVE LOCAL WARNINGS"])
        for alert in alerts:
            lines.append(
                f"  ! {alert.title}: {alert.value_percent:.1f}% "
                f"(threshold {alert.threshold_percent:.1f}%, "
                f"sustained for about {alert.duration_seconds:.0f}s)"
            )
    return "\n".join(lines)


def _render_history(summary: HistorySummary | None, hours: float) -> str:
    """Render the local history summary."""
    if summary is None:
        return f"No samples are stored for the last {hours:g} hours."
    return "\n".join(
        [
            f"SystemLens history — last {hours:g} hours",
            f"Samples: {summary.sample_count}",
            f"First sample: {summary.first_sample}",
            f"Last sample:  {summary.last_sample}",
            "",
            "Metric       Average    Maximum",
            f"CPU          {summary.average_cpu_percent:6.1f}%    {summary.max_cpu_percent:6.1f}%",
            f"Memory       {summary.average_memory_percent:6.1f}%    {summary.max_memory_percent:6.1f}%",
            f"Disk         {summary.average_disk_percent:6.1f}%    {summary.max_disk_percent:6.1f}%",
        ]
    )


def _render_diagnostics(report: DiagnosticReport) -> str:
    """Render evidence-based observations from local history."""
    lines = ["SystemLens diagnostics", report.summary]
    if not report.ready:
        return "\n".join(lines)
    lines.extend(
        [
            f"Compared {report.recent_samples} recent minute averages with "
            f"{report.baseline_samples} baseline minute averages.",
        ]
    )
    for finding in report.findings:
        lines.extend(["", f"{finding.title}", f"  {finding.evidence}"])
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="View local CPU, memory, disk, network, and process metrics."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="seconds between live updates (default: 2)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="print and save one snapshot, then exit",
    )
    subparsers = parser.add_subparsers(dest="command")
    history_parser = subparsers.add_parser(
        "history",
        help="summarize locally stored metrics",
    )
    history_parser.add_argument(
        "--hours",
        type=float,
        default=24.0,
        help="look back this many hours (default: 24)",
    )
    subparsers.add_parser(
        "diagnose",
        help="compare recent trends with the local baseline",
    )
    dashboard_parser = subparsers.add_parser(
        "dashboard",
        help="run the private, local web dashboard",
    )
    dashboard_parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="local port for the dashboard (default: 8765)",
    )
    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error("--interval must be greater than zero")
    if args.command == "history" and args.hours <= 0:
        parser.error("--hours must be greater than zero")
    if args.command == "dashboard" and not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    return args


def main() -> None:
    """Run the SystemLens monitor or local history summary."""
    args = _parse_args()
    if args.command == "dashboard":
        from systemlens.dashboard import run_dashboard

        run_dashboard(port=args.port, interval=args.interval)
        return
    if args.command == "history":
        with HistoryStore() as history:
            print(_render_history(history.summary(args.hours), args.hours))
        return
    if args.command == "diagnose":
        with HistoryStore() as history:
            samples = history.recent_samples(hours=1, limit=60)
        print(_render_diagnostics(analyze_samples(samples)))
        return

    with HistoryStore() as history:
        collector = SystemCollector()
        diagnostics = AlertEngine(interval=args.interval)
        try:
            while True:
                if not args.once:
                    time.sleep(args.interval)
                snapshot = collector.collect()
                history.record(snapshot)
                alerts = diagnostics.evaluate(snapshot)
                if sys.stdout.isatty() and not args.once:
                    print("\033[2J\033[H", end="")
                print(_render(snapshot, alerts), flush=True)
                if args.once:
                    break
        except KeyboardInterrupt:
            print("\nSystemLens stopped.")
