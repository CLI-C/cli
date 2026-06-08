"""Unified configuration management.

Replaces the scattered os.getenv() calls and custom load_dotenv() throughout the project.
Uses python-dotenv for .env file loading and pydantic for validation.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Load .env once at import time (only sets vars that are not already set)
load_dotenv(_PROJECT_ROOT / ".env", override=False)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _env_bool(name: str, default: bool = False) -> bool:
    return _env(name, str(int(default))).lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int = 0) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float = 0.0) -> float:
    try:
        return float(_env(name, str(default)))
    except ValueError:
        return default


# ── Paths ────────────────────────────────────────────────────────────
DATA_DIR: Path = _PROJECT_ROOT / "data"
PROCESSED_DIR: Path = DATA_DIR / "processed"
LOGS_DIR: Path = DATA_DIR / "logs"
EXCEPTION_DIR: Path = DATA_DIR / "exception"
SCREENSHOTS_DIR: Path = PROCESSED_DIR / "rpa_screenshots"
SAMPLES_DIR: Path = DATA_DIR / "recon_samples"

# Ensure runtime directories exist
for _d in (PROCESSED_DIR, LOGS_DIR, EXCEPTION_DIR, SCREENSHOTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# ── JSON file paths (canonical) ─────────────────────────────────────
LAST_REPORT_PATH: Path = PROCESSED_DIR / "recon_latest.json"
LAST_TICKETS_PATH: Path = PROCESSED_DIR / "recon_latest_tickets.json"
LAST_RPA_PATH: Path = PROCESSED_DIR / "recon_latest_rpa.json"
MOCK_TICKET_STORE_PATH: Path = PROCESSED_DIR / "mock_ticket_store.json"
FAILED_QUEUE_PATH: Path = EXCEPTION_DIR / "rpa_failed_queue.json"


# ── DeepSeek LLM ────────────────────────────────────────────────────
@dataclass(frozen=True)
class DeepSeekConfig:
    enabled: bool = field(default_factory=lambda: _env_bool("DEEPSEEK_ENABLE_LLM", False))
    api_key: str = field(default_factory=lambda: _env("DEEPSEEK_API_KEY"))
    base_url: str = field(default_factory=lambda: _env("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    model: str = field(default_factory=lambda: _env("DEEPSEEK_MODEL", "deepseek-v4-flash"))
    timeout_seconds: float = field(default_factory=lambda: _env_float("DEEPSEEK_TIMEOUT_SECONDS", 15.0))
    cost_mode: str = field(default_factory=lambda: _env("DEEPSEEK_COST_MODE", "balanced"))
    critic_mode: str = field(default_factory=lambda: _env("DEEPSEEK_CRITIC_MODE", "high_risk"))
    include_model_summary: bool = field(default_factory=lambda: _env_bool("DEEPSEEK_INCLUDE_MODEL_SUMMARY", False))
    plan_max_tokens: int = field(default_factory=lambda: _env_int("DEEPSEEK_PLAN_MAX_TOKENS", 700))
    draft_max_tokens: int = field(default_factory=lambda: _env_int("DEEPSEEK_DRAFT_MAX_TOKENS", 900))
    summary_max_tokens: int = field(default_factory=lambda: _env_int("DEEPSEEK_SUMMARY_MAX_TOKENS", 240))
    critic_max_tokens: int = field(default_factory=lambda: _env_int("DEEPSEEK_CRITIC_MAX_TOKENS", 700))


# ── Agent ────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class AgentConfig:
    max_steps: int = 10
    max_memory_entries: int = 100
    memory_db_path: Path = field(default_factory=lambda: DATA_DIR / "agent_memory.db")


# ── Ticket dispatch ─────────────────────────────────────────────────
@dataclass(frozen=True)
class DispatchConfig:
    max_retries: int = field(default_factory=lambda: _env_int("TICKET_DISPATCH_MAX_RETRIES", 0))
    timeout_ms: int = field(default_factory=lambda: _env_int("TICKET_DISPATCH_TIMEOUT_MS", 180_000))


# ── RPA ──────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class RpaConfig:
    browser: str = field(default_factory=lambda: _env("RPA_BROWSER", "chrome"))
    headless: bool = field(default_factory=lambda: _env_bool("RPA_HEADLESS", True))
    use_selenium_manager: bool = field(default_factory=lambda: _env_bool("RPA_USE_SELENIUM_MANAGER", False))
    driver_path: str = field(default_factory=lambda: _env("RPA_DRIVER_PATH", ""))
    wait_seconds: int = field(default_factory=lambda: _env_int("RPA_WAIT_SECONDS", 10))
    mock_ticket_base_url: str = field(default_factory=lambda: _env("MOCK_TICKET_BASE_URL", "http://127.0.0.1:8030/mock-ticket"))
    mock_ticket_username: str = field(default_factory=lambda: _env("MOCK_TICKET_USERNAME", "ops_user"))
    mock_ticket_password: str = field(default_factory=lambda: _env("MOCK_TICKET_PASSWORD", "P@ssw0rd"))


# ── Server ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ServerConfig:
    host: str = _env("HOST", "0.0.0.0")  # 0.0.0.0 for Docker/Railway
    port: int = _env_int("PORT", 8030)
    api_key: str = _env("API_KEY", "")  # 空 = 不启用认证


# ── Schedule ────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ScheduleConfig:
    enabled: bool = field(default_factory=lambda: _env_bool("SCHEDULE_ENABLED", False))
    interval_minutes: int = field(default_factory=lambda: _env_int("SCHEDULE_INTERVAL_MINUTES", 60))
    watch_dir: str = field(default_factory=lambda: _env("SCHEDULE_WATCH_DIR", ""))


# ── Singleton instances ──────────────────────────────────────────────
deepseek = DeepSeekConfig()
agent = AgentConfig()
dispatch = DispatchConfig()
rpa = RpaConfig()
server = ServerConfig()
schedule = ScheduleConfig()
