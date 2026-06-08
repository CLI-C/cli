"""Scheduled reconciliation runner using APScheduler."""
from __future__ import annotations

import time
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from services.core.logging import get_logger

log = get_logger("scheduler")

_scheduler: BackgroundScheduler | None = None


def start_scheduler(interval_minutes: int, watch_dir: str) -> None:
    """启动定时对账调度器。"""
    global _scheduler
    if _scheduler and _scheduler.running:
        return
    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        _run_scheduled_reconcile,
        trigger=IntervalTrigger(minutes=interval_minutes),
        id="scheduled_reconcile",
        replace_existing=True,
        kwargs={"watch_dir": watch_dir},
    )
    _scheduler.start()
    log.info(f"Scheduler started: interval={interval_minutes}min, watch_dir={watch_dir}")


def stop_scheduler() -> None:
    """停止调度器。"""
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        log.info("Scheduler stopped")
    _scheduler = None


def get_scheduler_status() -> dict:
    """获取调度器状态。"""
    if not _scheduler or not _scheduler.running:
        return {"running": False}
    jobs = _scheduler.get_jobs()
    return {
        "running": True,
        "jobs": [{"id": j.id, "next_run": str(j.next_run_time)} for j in jobs],
    }


def _run_scheduled_reconcile(watch_dir: str) -> None:
    """从 watch_dir 读取文件并执行对账。"""
    from services.recon.ingest import parse_triplet
    from services.recon.reconcile import reconcile
    from services.recon.rules_config import load_rules
    from services.core.repository import write_json
    from services.core.config import LAST_REPORT_PATH, PROCESSED_DIR

    watch_path = Path(watch_dir)
    if not watch_path.is_dir():
        log.warning(f"Watch dir does not exist: {watch_dir}")
        return

    files: dict[str, bytes] = {}
    for f in watch_path.iterdir():
        if f.suffix.lower() in (".csv", ".xlsx", ".xls"):
            files[f.name.lower()] = f.read_bytes()

    if len(files) < 3:
        log.info(f"Not enough files in {watch_dir} ({len(files)} found), skipping")
        return

    try:
        orders, payments, logistics, warnings = parse_triplet(files)
        rules = load_rules()
        report = reconcile(orders, payments, logistics, rules=rules or None)
        if warnings:
            report["data_quality"] = {"warning_count": len(warnings), "warnings": warnings[:50]}
        ts_path = PROCESSED_DIR / f"recon_{time.strftime('%Y%m%d_%H%M%S')}.json"
        write_json(ts_path, report)
        write_json(LAST_REPORT_PATH, report)
        log.info(f"Scheduled reconcile done: {report['total_orders']} orders")
    except Exception:
        log.exception("Scheduled reconcile failed")
