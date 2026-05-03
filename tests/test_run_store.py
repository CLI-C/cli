from __future__ import annotations

import shutil
import unittest
import uuid
from pathlib import Path

from services.runtime.store import CaseLog, RunStore


class RunStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path("tests/_tmp") / f"run_store_{uuid.uuid4().hex}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "run_logs.db"
        self.store = RunStore(self.db_path)

    def tearDown(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)

    def test_log_case_and_metrics(self) -> None:
        self.store.ensure_run("run_1", "batch_x")
        self.store.log_case(
            CaseLog(
                run_id="run_1",
                sample_id="SAMPLE-00001",
                invoice_no="INV-1",
                decision="auto_post",
                risk_level="low",
                exception_type=None,
                next_action="post_to_erp",
                reason="ok",
                agent_summary="summary",
                duration_ms=12,
                record_path="x.json",
            )
        )
        self.store.log_case(
            CaseLog(
                run_id="run_1",
                sample_id="SAMPLE-00002",
                invoice_no="INV-2",
                decision="manual_review",
                risk_level="medium",
                exception_type="missing_po",
                next_action="route_for_approval",
                reason="missing",
                agent_summary="summary2",
                duration_ms=8,
                record_path="y.json",
            )
        )
        self.store.add_exception(
            run_id="run_1",
            sample_id="SAMPLE-00002",
            invoice_no="INV-2",
            exception_type="missing_po",
            risk_level="medium",
            reason="missing",
            supplier_email_subject="subject",
            supplier_email_body="body",
            review_checklist=["a", "b"],
        )

        metrics = self.store.get_global_metrics()
        self.assertEqual(metrics["total_cases"], 2)
        self.assertEqual(metrics["auto_post_cases"], 1)
        self.assertEqual(metrics["manual_review_cases"], 1)
        self.assertEqual(metrics["reject_cases"], 0)

        exceptions = self.store.list_exceptions(status="open")
        self.assertEqual(len(exceptions), 1)
        self.assertEqual(exceptions[0]["exception_type"], "missing_po")

        out_csv = self.store.export_exceptions_csv(self.root / "exceptions.csv")
        self.assertTrue(out_csv.exists())
        self.assertGreater(out_csv.stat().st_size, 0)


if __name__ == "__main__":
    unittest.main()

