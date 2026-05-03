from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


class AlertLog:
    def __init__(self, log_dir: Path | str = Path("data/logs")) -> None:
        self.log_dir = Path(log_dir)

    def log(self, level: str, category: str, msg: str, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
        level = level.upper()
        if level not in {"INFO", "WARN", "ERROR"}:
            raise ValueError(f"unsupported alert level: {level}")

        entry = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "level": level,
            "category": category,
            "message": msg,
            "context": ctx or {},
        }
        path = self._today_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def get_recent_alerts(self, n: int = 50) -> list[dict[str, Any]]:
        if n <= 0 or not self.log_dir.exists():
            return []

        entries: list[dict[str, Any]] = []
        for path in sorted(self.log_dir.glob("recon_alerts_*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict):
                    entries.append(item)
        return entries[-n:]

    def check_thresholds(self, stats: dict[str, Any]) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []

        failure_rate = self._failure_rate(stats)
        if failure_rate is not None and failure_rate > 0.05:
            alerts.append(
                self.log(
                    "WARN",
                    "run_failure_rate",
                    "Run failure rate exceeded 5%.",
                    {"failure_rate": round(failure_rate, 4), **stats},
                )
            )

        failure_streak = self._first_number(
            stats,
            "consecutive_ticket_failures",
            "ticket_failure_streak",
            "consecutive_failures",
        )
        if failure_streak is not None and failure_streak > 10:
            alerts.append(
                self.log(
                    "ERROR",
                    "ticket_failure_streak",
                    "Ticket failures exceeded 10 consecutive orders.",
                    {"consecutive_ticket_failures": int(failure_streak), **stats},
                )
            )

        processing_ms = self._first_number(
            stats,
            "single_processing_ms",
            "processing_ms",
            "max_processing_ms",
            "duration_ms",
        )
        if processing_ms is not None and processing_ms > 30000:
            alerts.append(
                self.log(
                    "WARN",
                    "processing_latency",
                    "Single order processing exceeded 30 seconds.",
                    {"processing_ms": int(processing_ms), **stats},
                )
            )

        return alerts

    def _today_path(self) -> Path:
        return self.log_dir / f"recon_alerts_{datetime.now().strftime('%Y%m%d')}.jsonl"

    def _failure_rate(self, stats: dict[str, Any]) -> float | None:
        value = self._first_number(stats, "run_failure_rate", "failure_rate")
        if value is not None:
            return value / 100 if value > 1 else value

        failed = self._first_number(stats, "failed_total", "failed_orders", "ticket_failed_total")
        total = self._first_number(stats, "processed_total", "total_orders", "ticket_total")
        if failed is None or total in (None, 0):
            return None
        return failed / total

    def _first_number(self, data: dict[str, Any], *keys: str) -> float | None:
        for key in keys:
            if key not in data:
                continue
            try:
                return float(data[key])
            except (TypeError, ValueError):
                continue
        return None
