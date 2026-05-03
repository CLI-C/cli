from __future__ import annotations

import shutil
import unittest
import uuid
from pathlib import Path

from dashboards.build_dashboard import build_dashboard
from services.runtime.store import CaseLog, RunStore


class DashboardBuildTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path("tests/_tmp") / f"dashboard_{uuid.uuid4().hex}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "run_logs.db"
        self.store = RunStore(self.db_path)

    def tearDown(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)

    def test_build_dashboard_writes_html(self) -> None:
        self.store.ensure_run("run_a", "batch_a")
        self.store.log_case(
            CaseLog(
                run_id="run_a",
                sample_id="SAMPLE-1",
                invoice_no="INV-1",
                decision="auto_post",
                risk_level="low",
                exception_type=None,
                next_action="post_to_erp",
                reason="ok",
                agent_summary="summary",
                duration_ms=11,
                record_path="a.json",
            )
        )
        out = build_dashboard(self.db_path, self.root / "dashboard.html")
        self.assertTrue(out.exists())
        html_text = out.read_text(encoding="utf-8")
        self.assertIn("应付自动化看板", html_text)
        self.assertIn("总处理量", html_text)


if __name__ == "__main__":
    unittest.main()
