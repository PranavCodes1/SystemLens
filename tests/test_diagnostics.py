"""Tests for transient alerts and local history diagnostics."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from systemlens.collectors.cpu import CpuMetrics
from systemlens.collectors.disk import DiskMetrics
from systemlens.collectors.memory import MemoryMetrics
from systemlens.collectors.network import NetworkMetrics
from systemlens.collectors.system import SystemSnapshot
from systemlens.diagnostics import AlertEngine, analyze_samples
from systemlens.storage import HistoryStore


def make_snapshot(
    cpu: float = 10.0,
    memory: float = 30.0,
    swap: float = 0.0,
    disk: float = 20.0,
) -> SystemSnapshot:
    return SystemSnapshot(
        hostname="test-host",
        operating_system="Linux-test",
        uptime_seconds=60.0,
        cpu=CpuMetrics(usage_percent=cpu, logical_cores=4, frequency_mhz=None),
        memory=MemoryMetrics(
            total_bytes=8 * 1024**3,
            used_bytes=2 * 1024**3,
            available_bytes=6 * 1024**3,
            usage_percent=memory,
            swap_total_bytes=4 * 1024**3,
            swap_used_bytes=0,
            swap_percent=swap,
        ),
        disk=DiskMetrics(
            total_bytes=100 * 1024**3,
            used_bytes=20 * 1024**3,
            free_bytes=80 * 1024**3,
            usage_percent=disk,
            read_bytes_per_second=0.0,
            write_bytes_per_second=0.0,
        ),
        network=NetworkMetrics(received_bytes_per_second=0.0, sent_bytes_per_second=0.0),
        processes=[],
    )


def make_window_samples(
    baseline_overrides: dict[str, float] | None = None,
    recent_overrides: dict[str, float] | None = None,
) -> list[dict[str, float | str]]:
    base_time = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
    baseline_defaults = {
        "cpu_percent": 15.0,
        "memory_percent": 50.0,
        "swap_percent": 0.0,
        "disk_percent": 40.0,
        "disk_read_bytes_per_second": 100_000.0,
        "disk_write_bytes_per_second": 100_000.0,
        "network_received_bytes_per_second": 50_000.0,
        "network_sent_bytes_per_second": 50_000.0,
    }
    baseline = {**baseline_defaults, **(baseline_overrides or {})}
    recent = {**baseline_defaults, **(recent_overrides or {})}

    rows: list[dict[str, float | str]] = []
    for minute in range(25):
        stamp = (base_time + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:00Z")
        rows.append({"captured_at": stamp, **baseline})
    for minute in range(25, 30):
        stamp = (base_time + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:00Z")
        rows.append({"captured_at": stamp, **recent})
    return rows


class TestAlertEngine(unittest.TestCase):
    def test_requires_three_consecutive_samples_and_resets(self) -> None:
        engine = AlertEngine(interval=2.0)
        self.assertEqual(engine.evaluate(make_snapshot(cpu=90.0)), [])
        self.assertEqual(engine.evaluate(make_snapshot(cpu=91.0)), [])
        alerts = engine.evaluate(make_snapshot(cpu=92.0))
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].key, "cpu")
        self.assertAlmostEqual(alerts[0].duration_seconds, 4.0)

        alerts = engine.evaluate(make_snapshot(cpu=95.0))
        self.assertAlmostEqual(alerts[0].duration_seconds, 6.0)

        # Dropping below threshold clears immediately and resets streak.
        self.assertEqual(engine.evaluate(make_snapshot(cpu=50.0)), [])
        self.assertEqual(engine.evaluate(make_snapshot(cpu=95.0)), [])

    def test_custom_thresholds_and_required_samples(self) -> None:
        engine = AlertEngine(interval=5.0, thresholds={"cpu": 60.0}, required_samples=2)
        self.assertEqual(engine.evaluate(make_snapshot(cpu=62.0)), [])
        alerts = engine.evaluate(make_snapshot(cpu=63.0))
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].key, "cpu")
        self.assertEqual(alerts[0].threshold_percent, 60.0)
        self.assertAlmostEqual(alerts[0].duration_seconds, 5.0)


class TestDiagnostics(unittest.TestCase):
    def test_not_ready_with_insufficient_history(self) -> None:
        report = analyze_samples([])
        self.assertFalse(report.ready)
        self.assertEqual(report.findings, [])

    def test_detects_no_change(self) -> None:
        report = analyze_samples(make_window_samples())
        self.assertTrue(report.ready)
        self.assertEqual(report.findings, [])

    def test_detects_cpu_and_io_and_network_rises(self) -> None:
        samples = make_window_samples(
            recent_overrides={
                "cpu_percent": 65.0,
                "disk_read_bytes_per_second": 8 * 1024 * 1024,
                "network_received_bytes_per_second": 10 * 1024 * 1024,
            }
        )
        report = analyze_samples(samples)
        keys = {finding.key for finding in report.findings}
        self.assertEqual(keys, {"cpu", "disk_io", "network"})

    def test_detects_memory_and_swap_from_history_store(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "history.sqlite3"
            now = datetime.now(timezone.utc)
            with HistoryStore(path=db_path) as store:
                for minute in range(30):
                    stamp = (now - timedelta(minutes=29 - minute)).isoformat()
                    memory = 55.0 if minute < 25 else 82.0
                    swap = 1.0 if minute < 25 else 12.0
                    store._connection.execute(
                        """
                        INSERT INTO metric_samples (
                            captured_at, cpu_percent, memory_percent, memory_used_bytes,
                            memory_total_bytes, swap_percent, disk_percent, disk_used_bytes,
                            disk_total_bytes, disk_read_bytes_per_second,
                            disk_write_bytes_per_second, network_received_bytes_per_second,
                            network_sent_bytes_per_second
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            stamp,
                            20.0,
                            memory,
                            4 * 1024**3,
                            8 * 1024**3,
                            swap,
                            30.0,
                            30 * 1024**3,
                            100 * 1024**3,
                            0.0,
                            0.0,
                            0.0,
                            0.0,
                        ),
                    )
                store._connection.commit()
                samples = store.recent_samples(hours=1, limit=60)

        report = analyze_samples(samples)
        self.assertTrue(report.ready)
        self.assertEqual([finding.key for finding in report.findings], ["memory_swap"])

    def test_detects_swap_only_rise(self) -> None:
        samples = make_window_samples(
            baseline_overrides={"swap_percent": 1.0},
            recent_overrides={"swap_percent": 8.0},
        )
        report = analyze_samples(samples)
        self.assertEqual([finding.key for finding in report.findings], ["swap"])


if __name__ == "__main__":
    unittest.main()
