"""Unified data persistence — JSON file helpers.

Replaces the duplicated _load_json / _write_json / _load_json_list definitions
scattered across router files with a single atomic-write implementation.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from services.core.config import LAST_REPORT_PATH, LAST_TICKETS_PATH, LAST_RPA_PATH


# ── Core helpers ─────────────────────────────────────────────────────

def load_json(path: Path) -> Any:
    """Load a JSON file. Returns None if the file is missing or invalid."""
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def load_json_list(path: Path) -> list:
    """Load a JSON file expected to contain a list. Returns [] on failure."""
    data = load_json(path)
    return data if isinstance(data, list) else []


def write_json(path: Path, data: Any) -> None:
    """Write data to a JSON file atomically (write tmp then rename)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


# ── Convenience wrappers for the 3 standard output paths ─────────────

def get_report() -> dict | None:
    return load_json(LAST_REPORT_PATH)


def save_report(data: dict) -> None:
    write_json(LAST_REPORT_PATH, data)


def get_tickets() -> list:
    return load_json_list(LAST_TICKETS_PATH)


def save_tickets(data: list) -> None:
    write_json(LAST_TICKETS_PATH, data)


def get_rpa_result() -> dict | None:
    return load_json(LAST_RPA_PATH)


def save_rpa_result(data: dict) -> None:
    write_json(LAST_RPA_PATH, data)
