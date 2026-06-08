"""Tests for the scheduled reconciliation runner."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from services.scheduler.runner import (
    start_scheduler,
    stop_scheduler,
    get_scheduler_status,
    _run_scheduled_reconcile,
)
from services.core.config import PROCESSED_DIR, LAST_REPORT_PATH
from services.core.repository import load_json


class TestSchedulerLifecycle:
    def teardown_method(self):
        stop_scheduler()

    def test_initial_status_stopped(self):
        stop_scheduler()
        status = get_scheduler_status()
        assert status["running"] is False

    def test_start_and_stop(self):
        start_scheduler(interval_minutes=60, watch_dir="/tmp/nonexistent")
        status = get_scheduler_status()
        assert status["running"] is True
        assert len(status["jobs"]) == 1
        assert status["jobs"][0]["id"] == "scheduled_reconcile"

        stop_scheduler()
        status = get_scheduler_status()
        assert status["running"] is False

    def test_start_idempotent(self):
        start_scheduler(60, "/tmp")
        start_scheduler(60, "/tmp")  # should not error
        status = get_scheduler_status()
        assert status["running"] is True
        stop_scheduler()


class TestScheduledReconcile:
    def test_insufficient_files_skips(self, tmp_path: Path):
        """Should skip if fewer than 3 files found."""
        (tmp_path / "orders.csv").write_text("a,b\n1,2\n")
        _run_scheduled_reconcile(str(tmp_path))
        # No crash, no report generated from this run

    def test_reconcile_from_directory(self, tmp_path: Path):
        """Should produce a report when 3 valid CSV files are present."""
        orders = tmp_path / "orders.csv"
        orders.write_text(
            "order_id,order_status,order_amount,currency,order_time,store_id,channel\n"
            "O1,paid,100.00,CNY,2026-01-01T00:00:00,STORE_A,wechat\n"
        )
        payments = tmp_path / "payments.csv"
        payments.write_text(
            "payment_id,order_id,pay_status,pay_amount,pay_channel,pay_time,refund_amount\n"
            "P1,O1,success,100.00,wechat,2026-01-01T00:01:00,0\n"
        )
        logistics = tmp_path / "logistics.csv"
        logistics.write_text(
            "shipment_id,order_id,logistics_status,ship_time,sign_time\n"
            "S1,O1,signed,2026-01-01T00:10:00,2026-01-02T00:00:00\n"
        )

        before = len(list(PROCESSED_DIR.glob("recon_*.json")))
        _run_scheduled_reconcile(str(tmp_path))
        after = len(list(PROCESSED_DIR.glob("recon_*.json")))

        assert after >= before + 1
        report = load_json(LAST_REPORT_PATH)
        assert report is not None
        assert report["total_orders"] == 1
        assert report["decision_distribution"]["auto_pass"] == 1

    def test_nonexistent_dir_skips(self, tmp_path: Path):
        _run_scheduled_reconcile(str(tmp_path / "nonexistent"))
        # No crash
