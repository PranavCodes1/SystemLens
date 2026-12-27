"""Command-line interface for SystemLens."""

import argparse
from dataclasses import asdict
import json
import signal
import sys
import threading
import time

from systemlens.collectors import SystemCollector, SystemSnapshot
from systemlens.config import load_alert_config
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

    cpu_detail = f"{cpu.logical_cores} logical cores"
    if cpu.frequency_mhz:
        cpu_detail += f", {cpu.frequency_mhz:.0f} MHz"

    lines = [
        f"SystemLens — {snapshot.hostname}",
        f"{snapshot.operating_system} | Uptime: {_format_duration(snapshot.uptime_seconds)}",
        "",
        "SYSTEM",
        f"  CPU       {cpu.usage_percent:5.1f}%  ({cpu_detail})",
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
    parser.add_argument(
        "--db",
        default=None,
        help="path to the local SQLite history database",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="path to the local TOML config file",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit JSON output (with --once, history, or diagnose)",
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
    history_parser.add_argument(
        "--db",
        default=argparse.SUPPRESS,
        help="path to the local SQLite history database",
    )
    history_parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit JSON output",
    )
    diagnose_parser = subparsers.add_parser(
        "diagnose",
        help="compare recent trends with the local baseline",
    )
    diagnose_parser.add_argument(
        "--db",
        default=argparse.SUPPRESS,
        help="path to the local SQLite history database",
    )
    diagnose_parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit JSON output",
    )
    monitor_parser = subparsers.add_parser(
        "monitor",
        help="record local metrics quietly without terminal redraws",
    )
    monitor_parser.add_argument(
        "--interval",
        type=float,
        default=argparse.SUPPRESS,
        help="seconds between samples (default: 2)",
    )
    monitor_parser.add_argument(
        "--db",
        default=argparse.SUPPRESS,
        help="path to the local SQLite history database",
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
    dashboard_parser.add_argument(
        "--db",
        default=argparse.SUPPRESS,
        help="path to the local SQLite history database",
    )
    dashboard_parser.add_argument(
        "--config",
        default=argparse.SUPPRESS,
        help="path to the local TOML config file",
    )
    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error("--interval must be greater than zero")
    if args.command == "history" and args.hours <= 0:
        parser.error("--hours must be greater than zero")
    if args.command == "dashboard" and not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    if args.json and args.command is None and not args.once:
        parser.error("--json can only be used with --once, history, or diagnose")
    if args.json and args.command in ("dashboard", "monitor"):
        parser.error(f"--json cannot be used with {args.command}")
    return args


def _run_headless_monitor(interval: float, db_path: str | None) -> None:
    """Collect and save metrics without ANSI terminal output."""
    stop_event = threading.Event()

    def _handle_stop(signum: int, frame: object) -> None:
        stop_event.set()

    previous_sigterm = signal.signal(signal.SIGTERM, _handle_stop)
    collector = SystemCollector()
    wait_seconds = min(interval, 0.25)
    try:
        with HistoryStore(path=db_path) as history:
            while not stop_event.wait(wait_seconds):
                wait_seconds = interval
                snapshot = collector.collect()
                history.record(snapshot)
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)


def main() -> None:
    """Run the SystemLens monitor or local history summary."""
    args = _parse_args()
    if args.command == "dashboard":
        from systemlens.dashboard import run_dashboard

        run_dashboard(
            port=args.port,
            interval=args.interval,
            db_path=args.db,
            config_path=args.config,
        )
        return
    if args.command == "monitor":
        _run_headless_monitor(interval=args.interval, db_path=args.db)
        return
    if args.command == "history":
        with HistoryStore(path=args.db) as history:
            summary = history.summary(args.hours)
        if args.json:
            print(
                json.dumps(
                    {
                        "hours": args.hours,
                        "summary": asdict(summary) if summary else None,
                    },
                    indent=2,
                )
            )
            return
        print(_render_history(summary, args.hours))
        return
    if args.command == "diagnose":
        with HistoryStore(path=args.db) as history:
            samples = history.recent_samples(hours=1, limit=60)
        report = analyze_samples(samples)
        if args.json:
            print(json.dumps(asdict(report), indent=2))
            return
        print(_render_diagnostics(report))
        return

    alert_config = load_alert_config(args.config)
    with HistoryStore(path=args.db) as history:
        collector = SystemCollector()
        diagnostics = AlertEngine(
            interval=args.interval,
            thresholds=alert_config.thresholds,
            required_samples=alert_config.required_samples,
        )
        try:
            while True:
                if not args.once:
                    time.sleep(args.interval)
                snapshot = collector.collect()
                history.record(snapshot)
                alerts = diagnostics.evaluate(snapshot)
                if args.once and args.json:
                    print(
                        json.dumps(
                            {
                                **asdict(snapshot),
                                "alerts": [asdict(alert) for alert in alerts],
                            },
                            indent=2,
                        )
                    )
                    break
                if sys.stdout.isatty() and not args.once:
                    print("\033[2J\033[H", end="")
                print(_render(snapshot, alerts), flush=True)
                if args.once:
                    break
        except KeyboardInterrupt:
            print("\nSystemLens stopped.")
