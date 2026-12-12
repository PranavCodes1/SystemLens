"""Loopback-only dashboard backed by local metrics and history."""

from dataclasses import asdict
import math
import threading
from typing import Any

from flask import Flask, abort, jsonify, render_template, request

from systemlens.collectors import SystemCollector, SystemSnapshot
from systemlens.diagnostics import Alert, AlertEngine, analyze_samples
from systemlens.storage import HistoryStore


class DashboardMonitor:
    """Collect metrics in the background and save them to local history."""

    def __init__(self, interval: float = 2.0) -> None:
        self.interval = interval
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._latest: SystemSnapshot | None = None
        self._alerts: list[Alert] = []
        self._thread = threading.Thread(
            target=self._collect_loop,
            name="systemlens-local-monitor",
            daemon=True,
        )

    def start(self) -> None:
        """Start local periodic collection."""
        self._thread.start()

    def stop(self) -> None:
        """Stop the collector thread."""
        self._stop_event.set()
        self._thread.join(timeout=self.interval + 1)

    def current_state(self) -> tuple[SystemSnapshot | None, list[Alert]]:
        """Return the latest snapshot and its transient active alerts."""
        with self._lock:
            return self._latest, list(self._alerts)

    def _collect_loop(self) -> None:
        collector = SystemCollector()
        diagnostics = AlertEngine(interval=self.interval)
        with HistoryStore() as history:
            while not self._stop_event.wait(self.interval):
                snapshot = collector.collect()
                history.record(snapshot)
                alerts = diagnostics.evaluate(snapshot)
                with self._lock:
                    self._latest = snapshot
                    self._alerts = alerts


def create_app(monitor: DashboardMonitor) -> Flask:
    """Create the local dashboard web application."""
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["DEBUG"] = False
    app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]

    @app.after_request
    def set_private_response_headers(response: Any) -> Any:
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; img-src 'self' data:; base-uri 'self'; "
            "form-action 'none'; frame-ancestors 'none'"
        )
        return response

    @app.get("/")
    def dashboard_page() -> str:
        return render_template("dashboard.html")

    @app.get("/api/current")
    def current_metrics() -> Any:
        snapshot, alerts = monitor.current_state()
        if snapshot is None:
            return jsonify({"error": "Collecting the first local sample."}), 503
        return jsonify(
            {
                "hostname": snapshot.hostname,
                "operating_system": snapshot.operating_system,
                "uptime_seconds": snapshot.uptime_seconds,
                "cpu": asdict(snapshot.cpu),
                "memory": asdict(snapshot.memory),
                "disk": asdict(snapshot.disk),
                "network": asdict(snapshot.network),
                "processes": [asdict(process) for process in snapshot.processes],
                "alerts": [asdict(alert) for alert in alerts],
            }
        )

    @app.get("/api/history")
    def history_metrics() -> Any:
        raw_hours = request.args.get("hours", "24")
        try:
            hours = float(raw_hours)
        except ValueError:
            abort(400, description="hours must be a number")
        if not math.isfinite(hours) or not 0 < hours <= 168:
            abort(400, description="hours must be greater than 0 and at most 168")

        with HistoryStore() as history:
            summary = history.summary(hours)
            samples = history.recent_samples(hours=hours, limit=1440)
            markers = history.recent_markers(hours=hours)
        return jsonify(
            {
                "hours": hours,
                "summary": asdict(summary) if summary else None,
                "samples": samples,
                "markers": markers,
            }
        )

    @app.post("/api/markers")
    def create_timeline_marker() -> Any:
        origin = request.headers.get("Origin", "").rstrip("/")
        expected_origin = request.host_url.rstrip("/")
        if origin != expected_origin:
            abort(403, description="markers can only be added from this dashboard")
        if not request.is_json:
            abort(415, description="send a JSON marker note")
        payload = request.get_json(silent=True)
        note = payload.get("note") if isinstance(payload, dict) else None
        if not isinstance(note, str):
            abort(400, description="note must be text")
        try:
            with HistoryStore() as history:
                marker = history.add_marker(note)
        except ValueError as error:
            abort(400, description=str(error))
        return jsonify(marker), 201

    @app.get("/api/diagnostics")
    def recent_diagnostics() -> Any:
        with HistoryStore() as history:
            samples = history.recent_samples(hours=1, limit=60)
        return jsonify(asdict(analyze_samples(samples)))

    return app


def run_dashboard(port: int = 8765, interval: float = 2.0) -> None:
    """Run the dashboard on loopback only, with debug and reloader disabled."""
    monitor = DashboardMonitor(interval=interval)
    monitor.start()
    app = create_app(monitor)
    print(
        f"SystemLens dashboard is local to this device: http://127.0.0.1:{port}"
    )
    try:
        app.run(
            host="127.0.0.1",
            port=port,
            debug=False,
            use_reloader=False,
            threaded=True,
        )
    finally:
        monitor.stop()
