from __future__ import annotations

import csv
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class CaseLog:
    run_id: str
    sample_id: str
    invoice_no: str
    decision: str
    risk_level: str
    exception_type: Optional[str]
    next_action: str
    reason: str
    agent_summary: Optional[str]
    duration_ms: int
    record_path: str


class RunStore:
    def __init__(self, db_path: Path | str = Path("data/processed/run_logs.db")) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS run_sessions (
                    run_id TEXT PRIMARY KEY,
                    source_batch TEXT NOT NULL,
                    total_cases INTEGER DEFAULT 0,
                    auto_post_cases INTEGER DEFAULT 0,
                    manual_review_cases INTEGER DEFAULT 0,
                    reject_cases INTEGER DEFAULT 0,
                    avg_duration_ms REAL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS run_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    sample_id TEXT NOT NULL,
                    invoice_no TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    exception_type TEXT,
                    next_action TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    agent_summary TEXT,
                    duration_ms INTEGER NOT NULL,
                    record_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS exception_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    sample_id TEXT NOT NULL,
                    invoice_no TEXT NOT NULL,
                    exception_type TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    supplier_email_subject TEXT,
                    supplier_email_body TEXT,
                    review_checklist TEXT,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.commit()

    def ensure_run(self, run_id: str, source_batch: str) -> None:
        now = utc_now()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO run_sessions
                (run_id, source_batch, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, source_batch, now, now),
            )
            conn.commit()

    def log_case(self, case: CaseLog) -> None:
        now = utc_now()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO run_logs
                (run_id, sample_id, invoice_no, decision, risk_level, exception_type,
                 next_action, reason, agent_summary, duration_ms, record_path, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    case.run_id,
                    case.sample_id,
                    case.invoice_no,
                    case.decision,
                    case.risk_level,
                    case.exception_type,
                    case.next_action,
                    case.reason,
                    case.agent_summary,
                    case.duration_ms,
                    case.record_path,
                    now,
                ),
            )
            self._refresh_run_metrics(conn, case.run_id)
            conn.commit()

    def add_exception(
        self,
        run_id: str,
        sample_id: str,
        invoice_no: str,
        exception_type: str,
        risk_level: str,
        reason: str,
        supplier_email_subject: Optional[str],
        supplier_email_body: Optional[str],
        review_checklist: list[str],
    ) -> None:
        now = utc_now()
        checklist_text = "\n".join(review_checklist)
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO exception_queue
                (run_id, sample_id, invoice_no, exception_type, risk_level, reason,
                 supplier_email_subject, supplier_email_body, review_checklist, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    run_id,
                    sample_id,
                    invoice_no,
                    exception_type,
                    risk_level,
                    reason,
                    supplier_email_subject,
                    supplier_email_body,
                    checklist_text,
                    now,
                ),
            )
            conn.commit()

    def list_exceptions(self, status: str = "open", limit: int = 1000) -> list[dict[str, str]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT run_id, sample_id, invoice_no, exception_type, risk_level, reason,
                       supplier_email_subject, supplier_email_body, review_checklist, status, created_at
                FROM exception_queue
                WHERE status = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (status, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def export_exceptions_csv(self, output_path: Path, status: str = "open", limit: int = 100000) -> Path:
        rows = self.list_exceptions(status=status, limit=limit)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if not rows:
            output_path.write_text("", encoding="utf-8")
            return output_path
        fieldnames = list(rows[0].keys())
        with output_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        return output_path

    def get_global_metrics(self) -> dict[str, float | int]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_cases,
                    SUM(CASE WHEN decision='auto_post' THEN 1 ELSE 0 END) AS auto_post_cases,
                    SUM(CASE WHEN decision='manual_review' THEN 1 ELSE 0 END) AS manual_review_cases,
                    SUM(CASE WHEN decision='reject' THEN 1 ELSE 0 END) AS reject_cases,
                    AVG(duration_ms) AS avg_duration_ms
                FROM run_logs
                """
            ).fetchone()
            total = row["total_cases"] or 0
            auto_post = row["auto_post_cases"] or 0
            manual = row["manual_review_cases"] or 0
            reject = row["reject_cases"] or 0
            avg_duration = float(row["avg_duration_ms"] or 0.0)

        automation_rate = float(auto_post / total) if total else 0.0
        exception_rate = float((manual + reject) / total) if total else 0.0
        return {
            "total_cases": int(total),
            "auto_post_cases": int(auto_post),
            "manual_review_cases": int(manual),
            "reject_cases": int(reject),
            "avg_duration_ms": round(avg_duration, 2),
            "automation_rate": round(automation_rate, 4),
            "exception_rate": round(exception_rate, 4),
        }

    def list_recent_runs(self, limit: int = 20) -> list[dict[str, str | int | float]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT run_id, source_batch, total_cases, auto_post_cases, manual_review_cases,
                       reject_cases, avg_duration_ms, created_at, updated_at
                FROM run_sessions
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_exception_distribution(self, limit: int = 20) -> list[dict[str, str | int]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(exception_type, 'none') AS exception_type, COUNT(*) AS case_count
                FROM run_logs
                GROUP BY COALESCE(exception_type, 'none')
                ORDER BY case_count DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def _refresh_run_metrics(self, conn: sqlite3.Connection, run_id: str) -> None:
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS total_cases,
                SUM(CASE WHEN decision='auto_post' THEN 1 ELSE 0 END) AS auto_post_cases,
                SUM(CASE WHEN decision='manual_review' THEN 1 ELSE 0 END) AS manual_review_cases,
                SUM(CASE WHEN decision='reject' THEN 1 ELSE 0 END) AS reject_cases,
                AVG(duration_ms) AS avg_duration_ms
            FROM run_logs
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()

        conn.execute(
            """
            UPDATE run_sessions
            SET total_cases = ?,
                auto_post_cases = ?,
                manual_review_cases = ?,
                reject_cases = ?,
                avg_duration_ms = ?,
                updated_at = ?
            WHERE run_id = ?
            """,
            (
                int(agg["total_cases"] or 0),
                int(agg["auto_post_cases"] or 0),
                int(agg["manual_review_cases"] or 0),
                int(agg["reject_cases"] or 0),
                float(agg["avg_duration_ms"] or 0.0),
                utc_now(),
                run_id,
            ),
        )
