"""Command-line interface for SystemLens."""

import argparse
import sys
import time

from systemlens.collectors import SystemCollector, SystemSnapshot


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


def _render(snapshot: SystemSnapshot) -> str:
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
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="View live CPU, memory, disk, network, and process metrics."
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
        help="print one snapshot and exit",
    )
    args = parser.parse_args(argv)
    if args.interval <= 0:
        parser.error("--interval must be greater than zero")
    return args


def main() -> None:
    """Run the SystemLens terminal monitor."""
    args = _parse_args()
    collector = SystemCollector()
    try:
        while True:
            if not args.once:
                time.sleep(args.interval)
            snapshot = collector.collect()
            if sys.stdout.isatty() and not args.once:
                print("\033[2J\033[H", end="")
            print(_render(snapshot), flush=True)
            if args.once:
                break
    except KeyboardInterrupt:
        print("\nSystemLens stopped.")
