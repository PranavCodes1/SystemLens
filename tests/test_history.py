"""Tests for local SQLite history storage."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
from unittest.mock import patch

from systemlens.collectors.cpu import CpuMetrics
from systemlens.collectors.disk import DiskMetrics
from systemlens.collectors.memory import MemoryMetrics
from systemlens.collectors.network import NetworkMetrics
from systemlens.collectors.processes import ProcessMetrics
from systemlens.collectors.system import SystemSnapshot
from systemlens.storage import HistoryStore, default_db_path


def make_snapshot(
    cpu: float = 25.0,
    memory: float = 50.0,
    swap: float = 12.5,
    disk: float = 40.0,
) -> SystemSnapshot:
    return SystemSnapshot(
        hostname="test-host",
        operating_system="Linux-test",
        uptime_seconds=3600.0,
        cpu=CpuMetrics(usage_percent=cpu, logical_cores=8, frequency_mhz=2400.0),
        memory=MemoryMetrics(
            total_bytes=16 * 1024**3,
            used_bytes=8 * 1024**3,
            available_bytes=8 * 1024**3,
            usage_percent=memory,
            swap_total_bytes=4 * 1024**3,
            swap_used_bytes=int(4 * 1024**3 * (swap / 100.0)),
            swap_percent=swap,
        ),
        disk=DiskMetrics(
            total_bytes=100 * 1024**3,
            used_bytes=40 * 1024**3,
            free_bytes=60 * 1024**3,
            usage_percent=disk,
            read_bytes_per_second=1024.0,
            write_bytes_per_second=2048.0,
        ),
        network=NetworkMetrics(
            received_bytes_per_second=512.0,
            sent_bytes_per_second=256.0,
        ),
        processes=[
            ProcessMetrics(pid=123, name="secret-proc", cpu_percent=10.0, memory_percent=2.0)
        ],
    )


class TestHistoryStore(unittest.TestCase):
    def test_default_db_path_respects_xdg_data_home(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"XDG_DATA_HOME": tmpdir}, clear=False):
                self.assertEqual(
                    default_db_path(),
                    Path(tmpdir) / "systemlens" / "history.sqlite3",
                )

    def test_default_db_path_ignores_relative_xdg_data_home(self) -> None:
        with patch.dict(os.environ, {"XDG_DATA_HOME": "relative/path"}, clear=False):
            self.assertEqual(
                default_db_path(),
                Path.home() / ".local" / "share" / "systemlens" / "history.sqlite3",
            )

    def test_wal_mode_and_file_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            original_mode = stat.S_IMODE(Path(tmpdir).stat().st_mode)
            db_path = Path(tmpdir) / "history.sqlite3"
            with HistoryStore(path=db_path) as store:
                mode = store._connection.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(mode.lower(), "wal")
                self.assertEqual(stat.S_IMODE(db_path.stat().st_mode), 0o600)
            # Pre-existing custom parent directories should not have permissions tightened.
            self.assertEqual(stat.S_IMODE(Path(tmpdir).stat().st_mode), original_mode)

    def test_record_summary_and_recent_samples_include_swap(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "history.sqlite3"
            with HistoryStore(path=db_path) as store:
                store.record(make_snapshot(cpu=30.0, memory=60.0, swap=18.5, disk=45.0))
                store.record(make_snapshot(cpu=50.0, memory=70.0, swap=21.5, disk=45.0))

                summary = store.summary(hours=1)
                self.assertIsNotNone(summary)
                assert summary is not None
                self.assertEqual(summary.sample_count, 2)
                self.assertAlmostEqual(summary.average_cpu_percent, 40.0)
                self.assertAlmostEqual(summary.max_cpu_percent, 50.0)

                samples = store.recent_samples(hours=1)
                self.assertEqual(len(samples), 1)
                self.assertIn("swap_percent", samples[0])
                self.assertAlmostEqual(float(samples[0]["swap_percent"]), 20.0)

            # Verify process names are never persisted.
            raw = sqlite3.connect(db_path)
            try:
                tables = {
                    row[0]
                    for row in raw.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                self.assertEqual(tables, {"metric_samples", "timeline_markers"})
            finally:
                raw.close()

    def test_markers_validation_and_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "history.sqlite3"
            with HistoryStore(retention_days=7, path=db_path) as store:
                with self.assertRaises(ValueError):
                    store.add_marker("   ")
                with self.assertRaises(ValueError):
                    store.add_marker("x" * 161)

                added = store.add_marker("  Started   build  ")
                self.assertEqual(added["note"], "Started build")

                # Insert expired sample & marker directly and verify pruning on write.
                expired = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
                store._connection.execute(
                    "INSERT INTO timeline_markers(created_at, note) VALUES (?, ?)",
                    (expired, "old note"),
                )
                store._connection.commit()
                store.add_marker("recent note")

                markers = store.recent_markers(hours=24 * 10)
                self.assertEqual([m["note"] for m in markers], ["Started build", "recent note"])
                self.assertTrue(all(isinstance(m["id"], int) for m in markers))

                self.assertTrue(store.delete_marker(int(added["id"])))
                self.assertFalse(store.delete_marker(int(added["id"])))
                with self.assertRaises(ValueError):
                    store.delete_marker(0)
                remaining = store.recent_markers(hours=24 * 10)
                self.assertEqual([m["note"] for m in remaining], ["recent note"])


if __name__ == "__main__":
    unittest.main()
