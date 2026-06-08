"""Tests for services.core.repository — unified JSON persistence."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class LoadJsonTests(unittest.TestCase):
    """Test load_json and load_json_list."""

    def test_load_json_returns_data(self):
        from services.core.repository import load_json
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump({"key": "value"}, f)
            path = Path(f.name)
        try:
            result = load_json(path)
            self.assertEqual(result, {"key": "value"})
        finally:
            path.unlink()

    def test_load_json_missing_file(self):
        from services.core.repository import load_json
        result = load_json(Path("/nonexistent/path.json"))
        self.assertIsNone(result)

    def test_load_json_invalid_json(self):
        from services.core.repository import load_json
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
            f.write("not valid json {{{")
            path = Path(f.name)
        try:
            result = load_json(path)
            self.assertIsNone(result)
        finally:
            path.unlink()

    def test_load_json_list_returns_list(self):
        from services.core.repository import load_json_list
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump([{"a": 1}, {"b": 2}], f)
            path = Path(f.name)
        try:
            result = load_json_list(path)
            self.assertEqual(len(result), 2)
        finally:
            path.unlink()

    def test_load_json_list_non_list_returns_empty(self):
        from services.core.repository import load_json_list
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump({"not": "a list"}, f)
            path = Path(f.name)
        try:
            result = load_json_list(path)
            self.assertEqual(result, [])
        finally:
            path.unlink()

    def test_load_json_list_missing_file(self):
        from services.core.repository import load_json_list
        result = load_json_list(Path("/nonexistent/path.json"))
        self.assertEqual(result, [])


class WriteJsonTests(unittest.TestCase):
    """Test write_json atomic write."""

    def test_write_json_creates_file(self):
        from services.core.repository import write_json, load_json
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test.json"
            write_json(path, {"hello": "world"})
            result = load_json(path)
            self.assertEqual(result, {"hello": "world"})

    def test_write_json_creates_parent_dirs(self):
        from services.core.repository import write_json, load_json
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "sub" / "dir" / "test.json"
            write_json(path, [1, 2, 3])
            result = load_json(path)
            self.assertEqual(result, [1, 2, 3])

    def test_write_json_overwrites(self):
        from services.core.repository import write_json, load_json
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test.json"
            write_json(path, {"v": 1})
            write_json(path, {"v": 2})
            result = load_json(path)
            self.assertEqual(result["v"], 2)

    def test_write_json_no_temp_file_left_on_success(self):
        from services.core.repository import write_json
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "test.json"
            write_json(path, {"ok": True})
            tmp_files = list(Path(tmpdir).glob("*.tmp"))
            self.assertEqual(len(tmp_files), 0)


class ConvenienceWrapperTests(unittest.TestCase):
    """Test get_report / save_report / get_tickets / save_tickets / get_rpa_result / save_rpa_result."""

    def test_report_roundtrip(self):
        from services.core.repository import get_report, save_report
        from unittest.mock import patch
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = Path(f.name)
        try:
            with patch("services.core.repository.LAST_REPORT_PATH", path):
                self.assertIsNone(get_report())
                save_report({"total_orders": 42})
                result = get_report()
                self.assertEqual(result["total_orders"], 42)
        finally:
            path.unlink()

    def test_tickets_roundtrip(self):
        from services.core.repository import get_tickets, save_tickets
        from unittest.mock import patch
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = Path(f.name)
        try:
            with patch("services.core.repository.LAST_TICKETS_PATH", path):
                self.assertEqual(get_tickets(), [])
                save_tickets([{"ticket_no": "T1"}])
                result = get_tickets()
                self.assertEqual(len(result), 1)
        finally:
            path.unlink()

    def test_rpa_result_roundtrip(self):
        from services.core.repository import get_rpa_result, save_rpa_result
        from unittest.mock import patch
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = Path(f.name)
        try:
            with patch("services.core.repository.LAST_RPA_PATH", path):
                self.assertIsNone(get_rpa_result())
                save_rpa_result({"status": "ok"})
                result = get_rpa_result()
                self.assertEqual(result["status"], "ok")
        finally:
            path.unlink()


if __name__ == "__main__":
    unittest.main()
