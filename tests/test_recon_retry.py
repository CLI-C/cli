"""Tests for B-2 retry queue, alert log, and recon server integration."""

from __future__ import annotations

import shutil
import time
import unittest
from pathlib import Path
from uuid import uuid4

from services.recon.alert_log import AlertLog
from services.recon.retry_queue import RetryQueue


class ReconRetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = Path("tests/_tmp") / f"recon_retry_{uuid4().hex}"
        self.tmp_root.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_produces_ticket_on_first_attempt(self) -> None:
        """Ticket function succeeds on first call; retry_count=0."""
        rq = RetryQueue()
        rq.enqueue("ORDER-001", lambda *args, **kw: {"ticket_no": "TK-001"})
        result = rq.process_all({"results": [{"order_id": "ORDER-001", "decision": "exception"}]})
        self.assertEqual(result["success_total"], 1)
        self.assertEqual(result["failed_total"], 0)
        self.assertEqual(result["retry_total"], 0)
        self.assertEqual(result["tickets"][0]["ticket_no"], "TK-001")
        self.assertEqual(result["tickets"][0]["retry_count"], 0)

    def test_retries_on_failure_with_exponential_backoff(self) -> None:
        """Fails twice, succeeds on third attempt -> retry_count=2."""
        call_count = [0]

        def flaky(*args, **kw):  # noqa: ANN002, ANN003
            call_count[0] += 1
            if call_count[0] < 3:
                raise RuntimeError("transient")
            return {"ticket_no": "TK-003"}

        sleep_log: list[float] = []
        rq = RetryQueue(sleep_fn=sleep_log.append)
        rq.enqueue("ORDER-003", flaky)
        result = rq.process_all({"results": [{"order_id": "ORDER-003", "decision": "exception"}]})
        self.assertEqual(result["success_total"], 1)
        self.assertEqual(result["failed_total"], 0)
        self.assertEqual(result["tickets"][0]["retry_count"], 2)
        self.assertEqual(sleep_log, [1, 2])

    def test_writes_failed_orders_after_max_retries(self) -> None:
        """After 3 retries (4 attempts), order lands in failed queue."""
        queue_file = self.tmp_root / "failed.json"

        def always_fail(*args, **kw):  # noqa: ANN002, ANN003
            raise RuntimeError("boom")

        rq = RetryQueue(failed_queue_path=queue_file, sleep_fn=lambda _: None)
        rq.enqueue("ORDER-FAIL", always_fail)
        result = rq.process_all({"results": [{"order_id": "ORDER-FAIL", "decision": "exception"}]})
        self.assertEqual(result["success_total"], 0)
        self.assertEqual(result["failed_total"], 1)

        failed_orders = rq.get_failed_orders()
        self.assertEqual(len(failed_orders), 1)
        self.assertEqual(failed_orders[0]["order_id"], "ORDER-FAIL")
        self.assertEqual(failed_orders[0]["retry_count"], 3)
        self.assertEqual(failed_orders[0]["failure_reason"], "boom")

    def test_times_out_on_slow_ticket_fn(self) -> None:
        """If ticket_fn exceeds timeout_ms, treated as failure."""
        rq = RetryQueue(timeout_ms=50, failed_queue_path=self.tmp_root / "slow.json", sleep_fn=lambda _: None)

        def slow(*args, **kw):  # noqa: ANN002, ANN003
            time.sleep(0.2)
            return {"ticket_no": "slow"}

        rq.enqueue("ORDER-SLOW", slow)
        result = rq.process_all({"results": [{"order_id": "ORDER-SLOW", "decision": "exception"}]})
        self.assertEqual(result["failed_total"], 1)
        self.assertIn("timed out", result["failed"][0]["failure_reason"].lower())

    def test_merges_failures_by_order_id(self) -> None:
        """Repeated failures for same order_id update the existing entry."""
        queue_file = self.tmp_root / "merged.json"
        rq = RetryQueue(failed_queue_path=queue_file, sleep_fn=lambda _: None)

        rq.enqueue("ORD-DUP", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("first")))
        rq.process_all({"results": [{"order_id": "ORD-DUP", "decision": "exception"}]})

        rq.enqueue("ORD-DUP", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("second")))
        rq.process_all({"results": [{"order_id": "ORD-DUP", "decision": "exception"}]})

        failed = rq.get_failed_orders()
        self.assertEqual(len(failed), 1)

    def test_reports_accurate_summary_structure(self) -> None:
        """Return dict has all required keys."""
        rq = RetryQueue()
        rq.enqueue("SUM1", lambda *a, **kw: {"ticket_no": "S1"})
        result = rq.process_all({"results": [{"order_id": "SUM1", "decision": "exception"}]})
        for key in ("processed_total", "success_total", "failed_total", "retry_total", "duration_ms", "tickets", "failed"):
            self.assertIn(key, result)

    def test_returns_empty_when_no_failed_orders(self) -> None:
        """get_failed_orders returns [] when file does not exist."""
        rq = RetryQueue(failed_queue_path=self.tmp_root / "nonexistent.json")
        self.assertEqual(rq.get_failed_orders(), [])


class AlertLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_root = Path("tests/_tmp") / f"alert_log_{uuid4().hex}"
        self.tmp_root.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_writes_jsonl_entry(self) -> None:
        """Single log call produces one JSONL line."""
        log = AlertLog(log_dir=self.tmp_root)
        entry = log.log("INFO", "test_run", "run started", {"count": 5})
        self.assertEqual(entry["level"], "INFO")
        self.assertEqual(entry["category"], "test_run")
        self.assertEqual(entry["context"]["count"], 5)

        files = sorted(self.tmp_root.glob("recon_alerts_*.jsonl"))
        self.assertGreaterEqual(len(files), 1)
        lines = files[0].read_text(encoding="utf-8").strip().splitlines()
        self.assertGreaterEqual(len(lines), 1)

    def test_rejects_invalid_level(self) -> None:
        """Only INFO/WARN/ERROR are allowed."""
        log = AlertLog(log_dir=self.tmp_root)
        with self.assertRaisesRegex(ValueError, "unsupported"):
            log.log("DEBUG", "x", "msg")

    def test_reads_recent_alerts(self) -> None:
        """get_recent_alerts returns last n entries across files."""
        log = AlertLog(log_dir=self.tmp_root)
        for i in range(5):
            log.log("INFO", "seq", f"m{i}", {"i": i})
        recent = log.get_recent_alerts(3)
        self.assertEqual(len(recent), 3)
        self.assertEqual(recent[-1]["message"], "m4")

    def test_checks_high_failure_rate_threshold(self) -> None:
        """Failure rate > 5% triggers WARN alert."""
        log = AlertLog(log_dir=self.tmp_root)
        alerts = log.check_thresholds({"failed_total": 6, "processed_total": 100})
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "WARN")

    def test_checks_failure_streak_threshold(self) -> None:
        """Consecutive failures > 10 triggers ERROR alert."""
        log = AlertLog(log_dir=self.tmp_root)
        alerts = log.check_thresholds({"consecutive_ticket_failures": 11})
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "ERROR")

    def test_checks_processing_latency_threshold(self) -> None:
        """Processing > 30s triggers WARN."""
        log = AlertLog(log_dir=self.tmp_root)
        alerts = log.check_thresholds({"max_processing_ms": 35000})
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["level"], "WARN")

    def test_does_not_alert_on_normal_stats(self) -> None:
        """Normal stats produce no alerts."""
        log = AlertLog(log_dir=self.tmp_root)
        alerts = log.check_thresholds(
            {
                "failed_total": 1,
                "processed_total": 100,
                "consecutive_ticket_failures": 2,
                "max_processing_ms": 5000,
            }
        )
        self.assertEqual(alerts, [])


if __name__ == "__main__":
    unittest.main()
