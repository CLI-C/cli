"""Tests for the trends API endpoint and history glob fix."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from httpx import AsyncClient

from services.api.app import app
from services.core.config import PROCESSED_DIR
from services.core.repository import write_json


@pytest.fixture
def sample_reports(tmp_path: Path, monkeypatch):
    """Create sample historical reports for testing."""
    reports = []
    for i in range(3):
        ts = f"2026010{i+1}_120000"
        data = {
            "total_orders": 10 + i,
            "decision_distribution": {"auto_pass": 8 + i, "exception": 2},
            "automation_rate": round((8 + i) / (10 + i), 4),
            "exception_distribution": {
                "amount_mismatch": 1,
                "missing_payment_record": 1 + i,
            },
            "results": [],
        }
        reports.append((ts, data))
    return reports


class TestHistoryGlob:
    def test_excludes_tickets_files(self, tmp_path: Path, monkeypatch):
        """History should not include recon_tickets_*.json files."""
        monkeypatch.setattr("services.api.routers.data.PROCESSED_DIR", tmp_path)

        # Create a valid report
        write_json(tmp_path / "recon_20260101_120000.json", {
            "total_orders": 10,
            "decision_distribution": {"auto_pass": 10, "exception": 0},
            "automation_rate": 1.0,
            "exception_distribution": {},
        })
        # Create a tickets file that should be excluded
        write_json(tmp_path / "recon_tickets_20260101_120000.json", [{"ticket_no": "T1"}])

        import asyncio
        from services.api.routers.data import api_history

        result = asyncio.get_event_loop().run_until_complete(api_history(limit=10))
        data = json.loads(result.body)
        assert len(data) == 1
        assert data[0]["file"] == "recon_20260101_120000.json"


class TestTrendsEndpoint:
    def test_empty_trends(self, tmp_path: Path, monkeypatch):
        monkeypatch.setattr("services.api.routers.data.PROCESSED_DIR", tmp_path)

        import asyncio
        from services.api.routers.data import api_trends

        result = asyncio.get_event_loop().run_until_complete(api_trends())
        # JSONResponse wraps the dict; access via .body or directly
        data = result.body if hasattr(result, "body") else result
        if isinstance(data, bytes):
            data = json.loads(data)
        assert data["timestamps"] == []
        assert data["exception_trends"] == {}

    def test_trends_with_data(self, tmp_path: Path, monkeypatch, sample_reports):
        monkeypatch.setattr("services.api.routers.data.PROCESSED_DIR", tmp_path)

        for ts, report_data in sample_reports:
            write_json(tmp_path / f"recon_{ts}.json", report_data)

        import asyncio
        from services.api.routers.data import api_trends

        result = asyncio.get_event_loop().run_until_complete(api_trends(limit=10))
        data = result.body if hasattr(result, "body") else result
        if isinstance(data, bytes):
            data = json.loads(data)
        assert len(data["timestamps"]) == 3
        assert len(data["automation_rates"]) == 3
        assert "amount_mismatch" in data["exception_trends"]
        assert "missing_payment_record" in data["exception_trends"]
        assert len(data["exception_trends"]["missing_payment_record"]) == 3
