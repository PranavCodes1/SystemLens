"""Private, local-only storage for aggregate system history."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3

from systemlens.collectors.system import SystemSnapshot


DEFAULT_RETENTION_DAYS = 7


@dataclass(frozen=True)
class HistorySummary:
    """Aggregate metrics for a time window."""

    sample_count: int
    first_sample: str
    last_sample: str
    average_cpu_percent: float
    max_cpu_percent: float
    average_memory_percent: float
    max_memory_percent: float
    average_disk_percent: float
    max_disk_percent: float


class HistoryStore:
    """Store snapshots in a user-only SQLite database on this device."""

    def __init__(self, retention_days: int = DEFAULT_RETENTION_DAYS) -> None:
        if retention_days < 1:
            raise ValueError("retention_days must be at least 1")
        self.retention_days = retention_days
        self.path = Path.home() / ".local" / "share" / "systemlens" / "history.sqlite3"
        self._prepare_private_path()
        self._connection = sqlite3.connect(self.path)
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS metric_samples (
                id INTEGER PRIMARY KEY,
                captured_at TEXT NOT NULL,
                cpu_percent REAL NOT NULL,
                memory_percent REAL NOT NULL,
                memory_used_bytes INTEGER NOT NULL,
                memory_total_bytes INTEGER NOT NULL,
                swap_percent REAL NOT NULL,
                disk_percent REAL NOT NULL,
                disk_used_bytes INTEGER NOT NULL,
                disk_total_bytes INTEGER NOT NULL,
                disk_read_bytes_per_second REAL NOT NULL,
                disk_write_bytes_per_second REAL NOT NULL,
                network_received_bytes_per_second REAL NOT NULL,
                network_sent_bytes_per_second REAL NOT NULL
            )
            """
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_metric_samples_captured_at "
            "ON metric_samples(captured_at)"
        )
        self._connection.execute(
            """
            CREATE TABLE IF NOT EXISTS timeline_markers (
                id INTEGER PRIMARY KEY,
                created_at TEXT NOT NULL,
                note TEXT NOT NULL
            )
            """
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_timeline_markers_created_at "
            "ON timeline_markers(created_at)"
        )
        self._remove_expired_samples()
        self._connection.commit()
        os.chmod(self.path, 0o600)
        self._writes_since_cleanup = 0

    def _prepare_private_path(self) -> None:
        """Create a private data directory and database file."""
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        try:
            descriptor = os.open(
                self.path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError:
            os.chmod(self.path, 0o600)
        else:
            os.close(descriptor)

    def record(self, snapshot: SystemSnapshot) -> None:
        """Save aggregate metrics; process names and identifiers are omitted."""
        captured_at = datetime.now(timezone.utc).isoformat()
        memory = snapshot.memory
        disk = snapshot.disk
        network = snapshot.network
        self._connection.execute(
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
                captured_at,
                snapshot.cpu.usage_percent,
                memory.usage_percent,
                memory.used_bytes,
                memory.total_bytes,
                memory.swap_percent,
                disk.usage_percent,
                disk.used_bytes,
                disk.total_bytes,
                disk.read_bytes_per_second,
                disk.write_bytes_per_second,
                network.received_bytes_per_second,
                network.sent_bytes_per_second,
            ),
        )
        self._writes_since_cleanup += 1
        if self._writes_since_cleanup == 1 or self._writes_since_cleanup >= 100:
            self._remove_expired_samples()
            self._writes_since_cleanup = 0
        self._connection.commit()
        os.chmod(self.path, 0o600)

    def summary(self, hours: float = 24) -> HistorySummary | None:
        """Summarize samples from the requested number of recent hours."""
        if hours <= 0:
            raise ValueError("hours must be greater than zero")
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        row = self._connection.execute(
            """
            SELECT COUNT(*), MIN(captured_at), MAX(captured_at),
                   AVG(cpu_percent), MAX(cpu_percent),
                   AVG(memory_percent), MAX(memory_percent),
                   AVG(disk_percent), MAX(disk_percent)
            FROM metric_samples
            WHERE captured_at >= ?
            """,
            (cutoff,),
        ).fetchone()
        if not row or row[0] == 0:
            return None
        return HistorySummary(
            sample_count=row[0],
            first_sample=row[1],
            last_sample=row[2],
            average_cpu_percent=row[3],
            max_cpu_percent=row[4],
            average_memory_percent=row[5],
            max_memory_percent=row[6],
            average_disk_percent=row[7],
            max_disk_percent=row[8],
        )

    def recent_samples(
        self, hours: float = 24, limit: int = 1440
    ) -> list[dict[str, float | str]]:
        """Return minute-averaged metrics for a recent chart window."""
        if hours <= 0:
            raise ValueError("hours must be greater than zero")
        if limit < 1:
            raise ValueError("limit must be at least 1")
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        rows = self._connection.execute(
            """
            SELECT strftime('%Y-%m-%dT%H:%M:00Z', captured_at) AS minute,
                   AVG(cpu_percent), AVG(memory_percent), AVG(disk_percent),
                   AVG(disk_read_bytes_per_second),
                   AVG(disk_write_bytes_per_second),
                   AVG(network_received_bytes_per_second),
                   AVG(network_sent_bytes_per_second)
            FROM metric_samples
            WHERE captured_at >= ?
            GROUP BY minute
            ORDER BY minute DESC
            LIMIT ?
            """,
            (cutoff, min(limit, 10080)),
        ).fetchall()
        rows.reverse()
        return [
            {
                "captured_at": row[0],
                "cpu_percent": row[1],
                "memory_percent": row[2],
                "disk_percent": row[3],
                "disk_read_bytes_per_second": row[4],
                "disk_write_bytes_per_second": row[5],
                "network_received_bytes_per_second": row[6],
                "network_sent_bytes_per_second": row[7],
            }
            for row in rows
        ]

    def add_marker(self, note: str) -> dict[str, str]:
        """Save a short user-authored timeline note on this device."""
        if not isinstance(note, str):
            raise ValueError("note must be text")
        normalized = " ".join(note.split())
        if not normalized:
            raise ValueError("note cannot be empty")
        if len(normalized) > 160:
            raise ValueError("note must be 160 characters or fewer")
        created_at = datetime.now(timezone.utc).isoformat()
        self._connection.execute(
            "INSERT INTO timeline_markers(created_at, note) VALUES (?, ?)",
            (created_at, normalized),
        )
        self._remove_expired_samples()
        self._connection.commit()
        os.chmod(self.path, 0o600)
        return {"created_at": created_at, "note": normalized}

    def recent_markers(self, hours: float = 24, limit: int = 100) -> list[dict[str, str]]:
        """Return recent user-authored timeline notes in chronological order."""
        if hours <= 0:
            raise ValueError("hours must be greater than zero")
        if limit < 1:
            raise ValueError("limit must be at least 1")
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        rows = self._connection.execute(
            """
            SELECT created_at, note
            FROM timeline_markers
            WHERE created_at >= ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (cutoff, min(limit, 500)),
        ).fetchall()
        rows.reverse()
        return [{"created_at": row[0], "note": row[1]} for row in rows]

    def _remove_expired_samples(self) -> None:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(days=self.retention_days)
        ).isoformat()
        self._connection.execute(
            "DELETE FROM metric_samples WHERE captured_at < ?",
            (cutoff,),
        )
        self._connection.execute(
            "DELETE FROM timeline_markers WHERE created_at < ?",
            (cutoff,),
        )

    def close(self) -> None:
        """Close the database connection."""
        self._connection.close()

    def __enter__(self) -> "HistoryStore":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()
