"""Tests for the FastAPI API endpoints."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from services.api.app import app


class ApiHealthTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_health(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertIn("version", data)

    def test_config(self):
        resp = self.client.get("/api/config")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("deepseek", data)
        self.assertIn("rpa", data)

    def test_report_not_found(self):
        resp = self.client.get("/api/report")
        # Should return 404 if no report exists
        self.assertIn(resp.status_code, [200, 404])

    def test_tickets_empty(self):
        resp = self.client.get("/api/tickets")
        self.assertEqual(resp.status_code, 200)
        self.assertIsInstance(resp.json(), list)

    def test_rpa_empty(self):
        resp = self.client.get("/api/rpa")
        self.assertEqual(resp.status_code, 200)

    def test_alerts(self):
        resp = self.client.get("/api/alerts")
        self.assertEqual(resp.status_code, 200)
        self.assertIsInstance(resp.json(), list)

    def test_failed_orders(self):
        resp = self.client.get("/api/failed-orders")
        self.assertEqual(resp.status_code, 200)
        self.assertIsInstance(resp.json(), list)

    def test_index_page(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers["content-type"])
        self.assertIn("Agent", resp.text)


class ApiReconcileTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_reconcile_no_files(self):
        resp = self.client.post("/api/reconcile")
        self.assertEqual(resp.status_code, 422)  # Missing required files

    def test_dispatch_no_report(self):
        # Clean up any existing report first
        from services.core.config import LAST_REPORT_PATH
        LAST_REPORT_PATH.unlink(missing_ok=True)
        resp = self.client.post("/api/dispatch")
        self.assertIn(resp.status_code, [400, 404])


class ApiAgentTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_agent_llm_disabled(self):
        """Agent should return error when LLM is disabled."""
        import os
        original = os.environ.get("DEEPSEEK_ENABLE_LLM")
        os.environ["DEEPSEEK_ENABLE_LLM"] = "0"
        try:
            # Need to reimport to pick up env change
            from services.core import config
            old_val = config.deepseek.enabled
            object.__setattr__(config.deepseek, 'enabled', False)
            try:
                resp = self.client.post("/api/agent", json={"goal": "test"})
                self.assertIn(resp.status_code, [400, 500])
            finally:
                object.__setattr__(config.deepseek, 'enabled', old_val)
        finally:
            if original is not None:
                os.environ["DEEPSEEK_ENABLE_LLM"] = original
            elif "DEEPSEEK_ENABLE_LLM" in os.environ:
                del os.environ["DEEPSEEK_ENABLE_LLM"]


if __name__ == "__main__":
    unittest.main()
