"""Tests for the loopback-only Flask dashboard."""

from pathlib import Path
import tempfile
import unittest

from systemlens.collectors.cpu import CpuMetrics
from systemlens.collectors.disk import DiskMetrics
from systemlens.collectors.memory import MemoryMetrics
from systemlens.collectors.network import NetworkMetrics
from systemlens.collectors.system import SystemSnapshot
from systemlens.dashboard import DashboardMonitor, create_app
from systemlens.diagnostics import Alert
from systemlens.storage import HistoryStore


class StubMonitor(DashboardMonitor):
    def __init__(self, snapshot: SystemSnapshot | None, alerts: list[Alert] | None = None) -> None:
        self._snapshot = snapshot
        self._stub_alerts = alerts or []
        self.db_path = None

    def current_state(self) -> tuple[SystemSnapshot | None, list[Alert]]:
        return self._snapshot, list(self._stub_alerts)


def make_snapshot() -> SystemSnapshot:
    return SystemSnapshot(
        hostname="test-host",
        operating_system="Linux-test",
        uptime_seconds=7200.0,
        cpu=CpuMetrics(usage_percent=22.5, logical_cores=8, frequency_mhz=3100.0),
        memory=MemoryMetrics(
            total_bytes=16 * 1024**3,
            used_bytes=6 * 1024**3,
            available_bytes=10 * 1024**3,
            usage_percent=37.5,
            swap_total_bytes=4 * 1024**3,
            swap_used_bytes=512 * 1024**2,
            swap_percent=12.5,
        ),
        disk=DiskMetrics(
            total_bytes=200 * 1024**3,
            used_bytes=80 * 1024**3,
            free_bytes=120 * 1024**3,
            usage_percent=40.0,
            read_bytes_per_second=1024.0,
            write_bytes_per_second=2048.0,
        ),
        network=NetworkMetrics(received_bytes_per_second=4096.0, sent_bytes_per_second=1024.0),
        processes=[],
    )


class TestDashboardApp(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "history.sqlite3"
        self.app = create_app(StubMonitor(make_snapshot()), db_path=self.db_path)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_security_headers_and_page(self) -> None:
        response = self.client.get("/", base_url="http://127.0.0.1:8765")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("default-src 'self'", response.headers.get("Content-Security-Policy", ""))

    def test_current_returns_503_before_first_sample(self) -> None:
        app = create_app(StubMonitor(None), db_path=self.db_path)
        response = app.test_client().get("/api/current", base_url="http://127.0.0.1:8765")
        self.assertEqual(response.status_code, 503)

    def test_current_returns_snapshot(self) -> None:
        response = self.client.get("/api/current", base_url="http://127.0.0.1:8765")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["hostname"], "test-host")
        self.assertEqual(payload["cpu"]["frequency_mhz"], 3100.0)
        self.assertEqual(payload["memory"]["swap_percent"], 12.5)

    def test_history_validates_hours_and_returns_swap(self) -> None:
        with HistoryStore(path=self.db_path) as store:
            store.record(make_snapshot())

        bad = self.client.get("/api/history?hours=999", base_url="http://127.0.0.1:8765")
        self.assertEqual(bad.status_code, 400)
        bad_nan = self.client.get("/api/history?hours=nan", base_url="http://127.0.0.1:8765")
        self.assertEqual(bad_nan.status_code, 400)

        ok = self.client.get("/api/history?hours=6", base_url="http://127.0.0.1:8765")
        self.assertEqual(ok.status_code, 200)
        payload = ok.get_json()
        self.assertEqual(len(payload["samples"]), 1)
        self.assertEqual(payload["samples"][0]["swap_percent"], 12.5)

    def test_markers_require_same_origin_and_valid_json(self) -> None:
        wrong_origin = self.client.post(
            "/api/markers",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://evil.example"},
            json={"note": "blocked"},
        )
        self.assertEqual(wrong_origin.status_code, 403)

        not_json = self.client.post(
            "/api/markers",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://127.0.0.1:8765"},
            data="plain text",
        )
        self.assertEqual(not_json.status_code, 415)

        empty = self.client.post(
            "/api/markers",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://127.0.0.1:8765"},
            json={"note": "   "},
        )
        self.assertEqual(empty.status_code, 400)

        created = self.client.post(
            "/api/markers",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://127.0.0.1:8765"},
            json={"note": "Connected VPN"},
        )
        self.assertEqual(created.status_code, 201)
        marker = created.get_json()
        self.assertEqual(marker["note"], "Connected VPN")
        self.assertIsInstance(marker["id"], int)

        blocked_delete = self.client.delete(
            f"/api/markers/{marker['id']}",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://evil.example"},
        )
        self.assertEqual(blocked_delete.status_code, 403)

        deleted = self.client.delete(
            f"/api/markers/{marker['id']}",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://127.0.0.1:8765"},
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.get_json()["deleted"])

        missing = self.client.delete(
            f"/api/markers/{marker['id']}",
            base_url="http://127.0.0.1:8765",
            headers={"Origin": "http://127.0.0.1:8765"},
        )
        self.assertEqual(missing.status_code, 404)

    def test_diagnostics_endpoint(self) -> None:
        response = self.client.get("/api/diagnostics", base_url="http://127.0.0.1:8765")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["ready"])


if __name__ == "__main__":
    unittest.main()
