"""Local SQLite persistence for AI scan history and API import tracking."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .schemas import ParsedJamResult

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "scanner_history.db"


class ScanHistoryStore:
    """Lightweight append/update SQLite store for parsed game jam scans."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scans (
                    scan_id TEXT PRIMARY KEY,
                    source_url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    provider_used TEXT NOT NULL,
                    confidence_score REAL NOT NULL,
                    imported_jam_id TEXT,
                    created_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_scan(self, result: ParsedJamResult) -> None:
        """Persist or update a scan result."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO scans (
                    scan_id, source_url, title, provider_used,
                    confidence_score, imported_jam_id, created_at, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.scan_id,
                    result.source_url,
                    result.title,
                    result.provider_used,
                    result.confidence_score,
                    result.imported_jam_id,
                    result.created_at,
                    result.model_dump_json(),
                ),
            )
            conn.commit()

    def list_scans(self, limit: int = 50) -> list[ParsedJamResult]:
        """Return newest scan records first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM scans ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [ParsedJamResult.model_validate(json.loads(r["payload_json"])) for r in rows]

    def get_scan(self, scan_id: str) -> ParsedJamResult | None:
        """Fetch a single scan by ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM scans WHERE scan_id = ?", (scan_id,)
            ).fetchone()
        if not row:
            return None
        return ParsedJamResult.model_validate(json.loads(row["payload_json"]))

    def mark_imported(self, scan_id: str, jam_id: str) -> None:
        """Attach the created upstream jam ID to an existing scan record."""
        existing = self.get_scan(scan_id)
        if not existing:
            return
        existing.imported_jam_id = jam_id
        self.save_scan(existing)

    def delete_scan(self, scan_id: str) -> bool:
        """Delete a scan record by ID."""
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM scans WHERE scan_id = ?", (scan_id,))
            conn.commit()
            return cur.rowcount > 0
