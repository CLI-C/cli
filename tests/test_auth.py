"""Tests for API key authentication."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient


def _make_app_with_auth(api_key: str = ""):
    """Build a minimal FastAPI app with the same auth pattern as the real app."""
    from fastapi import Depends, HTTPException
    from fastapi.security import APIKeyHeader

    _api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

    async def verify_api_key(key: str | None = Depends(_api_key_header)):
        if api_key and key != api_key:
            raise HTTPException(status_code=401, detail="Invalid API key")
        return key

    app = FastAPI()

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/data", dependencies=[Depends(verify_api_key)])
    async def protected():
        return {"data": "secret"}

    return app


class AuthDisabledTests(unittest.TestCase):
    """When API_KEY is empty, all endpoints should be accessible."""

    def setUp(self):
        self.app = _make_app_with_auth(api_key="")
        self.client = TestClient(self.app)

    def test_health_no_key(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)

    def test_protected_no_key(self):
        resp = self.client.get("/api/data")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"], "secret")


class AuthEnabledTests(unittest.TestCase):
    """When API_KEY is set, protected endpoints require valid key."""

    def setUp(self):
        self.app = _make_app_with_auth(api_key="test-secret-key")
        self.client = TestClient(self.app)

    def test_health_no_key_still_works(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)

    def test_protected_no_key_returns_401(self):
        resp = self.client.get("/api/data")
        self.assertEqual(resp.status_code, 401)

    def test_protected_wrong_key_returns_401(self):
        resp = self.client.get("/api/data", headers={"X-API-Key": "wrong"})
        self.assertEqual(resp.status_code, 401)

    def test_protected_correct_key_returns_200(self):
        resp = self.client.get("/api/data", headers={"X-API-Key": "test-secret-key"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"], "secret")


class ConfigApiKeyTests(unittest.TestCase):
    """Test that api_key is present in ServerConfig."""

    def test_default_empty(self):
        from services.core.config import ServerConfig
        cfg = ServerConfig()
        self.assertEqual(cfg.api_key, "")

    def test_from_env(self):
        with patch.dict("os.environ", {"API_KEY": "my-key"}):
            from services.core.config import _env
            self.assertEqual(_env("API_KEY", ""), "my-key")


if __name__ == "__main__":
    unittest.main()
