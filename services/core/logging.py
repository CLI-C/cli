"""Structured logging with JSON output and request ID tracking.

Replaces the scattered print() statements throughout the project.
"""
from __future__ import annotations

import json
import logging
import sys
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from services.core.config import LOGS_DIR

# ── Request ID context ───────────────────────────────────────────────
_request_id: ContextVar[str] = ContextVar("request_id", default="-")


def set_request_id(rid: str | None = None) -> str:
    rid = rid or uuid.uuid4().hex[:12]
    _request_id.set(rid)
    return rid


def get_request_id() -> str:
    return _request_id.get()


# ── JSON formatter ───────────────────────────────────────────────────
class JsonFormatter(logging.Formatter):
    """Outputs each log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": get_request_id(),
        }
        if record.exc_info and record.exc_info[0]:
            entry["exception"] = self.formatException(record.exc_info)
        # Attach extra fields
        for key in ("tool", "order_id", "step", "duration_ms", "status"):
            val = getattr(record, key, None)
            if val is not None:
                entry[key] = val
        return json.dumps(entry, ensure_ascii=False)


# ── Console formatter (human-readable) ──────────────────────────────
class ConsoleFormatter(logging.Formatter):
    """Short, colored output for terminal."""

    COLORS = {
        "DEBUG": "\033[36m",    # cyan
        "INFO": "\033[32m",     # green
        "WARNING": "\033[33m",  # yellow
        "ERROR": "\033[31m",    # red
        "CRITICAL": "\033[35m", # magenta
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        rid = get_request_id()
        ts = datetime.now().strftime("%H:%M:%S")
        return f"{color}{ts} [{record.levelname:>7}]{self.RESET} [{rid}] {record.getMessage()}"


# ── Setup ────────────────────────────────────────────────────────────
_initialized = False


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure root logger with both console and file handlers."""
    global _initialized
    if _initialized:
        return logging.getLogger("rpa")

    root = logging.getLogger("rpa")
    root.setLevel(level)
    root.handlers.clear()

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(ConsoleFormatter())
    root.addHandler(console)

    # File handler (JSON, daily rotation by filename)
    log_file = LOGS_DIR / f"rpa_{datetime.now().strftime('%Y%m%d')}.jsonl"
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(JsonFormatter())
    root.addHandler(file_handler)

    _initialized = True
    return root


def get_logger(name: str) -> logging.Logger:
    """Get a child logger. Auto-initializes if needed."""
    if not _initialized:
        setup_logging()
    return logging.getLogger(f"rpa.{name}")
