"""Tests for services.core.config — centralized configuration."""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch


class ConfigLoadingTests(unittest.TestCase):
    """Test that config loads from environment variables correctly."""

    def test_deepseek_config_defaults(self):
        from services.core.config import DeepSeekConfig
        cfg = DeepSeekConfig()
        self.assertIsInstance(cfg.enabled, bool)
        self.assertIsInstance(cfg.model, str)
        self.assertIsInstance(cfg.timeout_seconds, float)
        self.assertGreater(cfg.timeout_seconds, 0)

    def test_deepseek_config_from_env(self):
        with patch.dict(os.environ, {"DEEPSEEK_ENABLE_LLM": "1", "DEEPSEEK_MODEL": "test-model"}):
            from services.core.config import _env_bool, _env
            self.assertTrue(_env_bool("DEEPSEEK_ENABLE_LLM", False))
            self.assertEqual(_env("DEEPSEEK_MODEL", ""), "test-model")

    def test_agent_config_defaults(self):
        from services.core.config import AgentConfig
        cfg = AgentConfig()
        self.assertEqual(cfg.max_steps, 10)
        self.assertGreater(cfg.max_memory_entries, 0)

    def test_dispatch_config_defaults(self):
        from services.core.config import DispatchConfig
        cfg = DispatchConfig()
        self.assertIsInstance(cfg.max_retries, int)
        self.assertIsInstance(cfg.timeout_ms, int)

    def test_rpa_config_defaults(self):
        from services.core.config import RpaConfig
        cfg = RpaConfig()
        self.assertIn(cfg.browser, ["chrome", "firefox", "edge"])
        self.assertIsInstance(cfg.headless, bool)

    def test_singleton_instances_exist(self):
        from services.core.config import deepseek, agent, dispatch, rpa, server
        self.assertIsNotNone(deepseek)
        self.assertIsNotNone(agent)
        self.assertIsNotNone(dispatch)
        self.assertIsNotNone(rpa)
        self.assertIsNotNone(server)

    def test_paths_are_path_objects(self):
        from services.core.config import DATA_DIR, PROCESSED_DIR, LOGS_DIR
        from pathlib import Path
        self.assertIsInstance(DATA_DIR, Path)
        self.assertIsInstance(PROCESSED_DIR, Path)
        self.assertIsInstance(LOGS_DIR, Path)

    def test_json_file_paths_defined(self):
        from services.core.config import LAST_REPORT_PATH, LAST_TICKETS_PATH, LAST_RPA_PATH
        self.assertTrue(str(LAST_REPORT_PATH).endswith(".json"))
        self.assertTrue(str(LAST_TICKETS_PATH).endswith(".json"))
        self.assertTrue(str(LAST_RPA_PATH).endswith(".json"))


class EnvHelperTests(unittest.TestCase):
    """Test the _env helper functions."""

    def test_env_returns_default(self):
        from services.core.config import _env
        self.assertEqual(_env("NONEXISTENT_VAR_XYZ", "fallback"), "fallback")

    def test_env_bool_true_values(self):
        from services.core.config import _env_bool
        for val in ["1", "true", "yes", "on", "True", "YES"]:
            with patch.dict(os.environ, {"TEST_BOOL": val}):
                self.assertTrue(_env_bool("TEST_BOOL", False), f"Failed for {val}")

    def test_env_bool_false_values(self):
        from services.core.config import _env_bool
        for val in ["0", "false", "no", "off", ""]:
            with patch.dict(os.environ, {"TEST_BOOL": val}):
                self.assertFalse(_env_bool("TEST_BOOL", True), f"Failed for {val}")

    def test_env_int_valid(self):
        from services.core.config import _env_int
        with patch.dict(os.environ, {"TEST_INT": "42"}):
            self.assertEqual(_env_int("TEST_INT", 0), 42)

    def test_env_int_invalid_returns_default(self):
        from services.core.config import _env_int
        with patch.dict(os.environ, {"TEST_INT": "not_a_number"}):
            self.assertEqual(_env_int("TEST_INT", 99), 99)

    def test_env_float_valid(self):
        from services.core.config import _env_float
        with patch.dict(os.environ, {"TEST_FLOAT": "3.14"}):
            self.assertAlmostEqual(_env_float("TEST_FLOAT", 0.0), 3.14)


if __name__ == "__main__":
    unittest.main()
