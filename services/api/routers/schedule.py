"""Schedule routes: start/stop/status for scheduled reconciliation."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from services.core.config import schedule as schedule_cfg

router = APIRouter()


@router.post("/api/schedule/start")
async def api_schedule_start():
    """启动定时对账。"""
    if not schedule_cfg.watch_dir:
        raise HTTPException(status_code=400, detail="SCHEDULE_WATCH_DIR 未配置")
    from services.scheduler.runner import start_scheduler
    start_scheduler(schedule_cfg.interval_minutes, schedule_cfg.watch_dir)
    return JSONResponse({
        "status": "started",
        "interval_minutes": schedule_cfg.interval_minutes,
        "watch_dir": schedule_cfg.watch_dir,
    })


@router.post("/api/schedule/stop")
async def api_schedule_stop():
    """停止定时对账。"""
    from services.scheduler.runner import stop_scheduler
    stop_scheduler()
    return JSONResponse({"status": "stopped"})


@router.get("/api/schedule/status")
async def api_schedule_status():
    """获取调度器状态。"""
    from services.scheduler.runner import get_scheduler_status
    return JSONResponse(get_scheduler_status())
