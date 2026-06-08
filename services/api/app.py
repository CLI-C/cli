"""Unified FastAPI application.

Replaces the three separate http.server implementations:
- recon_server.py (port 8030) — reconciliation workbench
- local_server.py (port 8010) — invoice evaluation API
- upload_server.py (port 8020) — file upload analyzer

All functionality is now served from a single FastAPI app on port 8030.
"""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.security import APIKeyHeader
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from services.core.config import (
    server as server_cfg,
    deepseek as ds_cfg,
    LAST_REPORT_PATH, LAST_TICKETS_PATH, LAST_RPA_PATH,
)
from services.core.logging import setup_logging, get_logger, set_request_id
from services.core.repository import load_json, load_json_list

# Initialize logging
setup_logging()
log = get_logger("api")

# ── API Key Auth ────────────────────────────────────────────────────
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(api_key: str | None = Depends(_api_key_header)):
    if server_cfg.api_key and api_key != server_cfg.api_key:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return api_key


# ── App ──────────────────────────────────────────────────────────────
app = FastAPI(
    title="Agent+RPA 对账平台",
    description="电商对账 Agent + RPA 自动化平台",
    version="2.0.0",
)

# Static files and templates
_STATIC_DIR = Path(__file__).parent / "static"
_TEMPLATE_DIR = Path(__file__).parent / "templates"
_STATIC_DIR.mkdir(parents=True, exist_ok=True)
_TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(_TEMPLATE_DIR))


# ── Middleware ────────────────────────────────────────────────────────
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    rid = set_request_id(uuid.uuid4().hex[:12])
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    return response


# ── Include routers ──────────────────────────────────────────────────
from services.api.routers import recon, agent, rpa, data, workflow, schedule  # noqa: E402

app.include_router(recon.router, dependencies=[Depends(verify_api_key)])
app.include_router(agent.router, dependencies=[Depends(verify_api_key)])
app.include_router(rpa.router, dependencies=[Depends(verify_api_key)])
app.include_router(data.router, dependencies=[Depends(verify_api_key)])
app.include_router(workflow.router, dependencies=[Depends(verify_api_key)])
app.include_router(schedule.router, dependencies=[Depends(verify_api_key)])


# ── Health & Info ────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "version": "2.0.0", "timestamp": time.time()}


@app.get("/api/config")
async def runtime_config():
    from services.core.config import rpa as rpa_cfg, dispatch as dispatch_cfg, schedule as schedule_cfg
    return {
        "deepseek": {
            "enabled": ds_cfg.enabled,
            "model": ds_cfg.model,
            "cost_mode": ds_cfg.cost_mode,
            "critic_mode": ds_cfg.critic_mode,
        },
        "rpa": {
            "browser": rpa_cfg.browser,
            "headless": rpa_cfg.headless,
        },
        "dispatch": {
            "max_retries": dispatch_cfg.max_retries,
            "timeout_ms": dispatch_cfg.timeout_ms,
        },
        "schedule": {
            "enabled": schedule_cfg.enabled,
            "interval_minutes": schedule_cfg.interval_minutes,
            "watch_dir": schedule_cfg.watch_dir,
        },
        "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


# ── WebSocket: Real-time updates ─────────────────────────────────────
class ConnectionManager:
    """Manages WebSocket connections for real-time updates."""

    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)
        log.info(f"WebSocket connected ({len(self.active)} active)")

    def disconnect(self, ws: WebSocket):
        if ws in self.active:
            self.active.remove(ws)
        log.info(f"WebSocket disconnected ({len(self.active)} active)")

    async def broadcast(self, message: dict):
        for ws in self.active[:]:
            try:
                await ws.send_json(message)
            except Exception:
                self.active.remove(ws)


ws_manager = ConnectionManager()


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        while True:
            data = await ws.receive_text()
            if data == "ping":
                await ws.send_json({"type": "pong"})
            elif data == "status":
                report = load_json(LAST_REPORT_PATH)
                tickets = load_json_list(LAST_TICKETS_PATH)
                await ws.send_json({
                    "type": "status",
                    "has_report": report is not None,
                    "ticket_count": len(tickets),
                })
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)


# ── Web UI ───────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Main dashboard page."""
    report = load_json(LAST_REPORT_PATH)
    tickets = load_json_list(LAST_TICKETS_PATH)
    rpa_data = load_json(LAST_RPA_PATH)

    total_orders = report.get("total_orders", 0) if report else 0
    decision_dist = report.get("decision_distribution", {}) if report else {}
    exception_dist = report.get("exception_distribution", {}) if report else {}
    automation_rate = report.get("automation_rate", 0) if report else 0

    pending = sum(1 for t in tickets if t.get("approval_status") == "pending")
    approved = sum(1 for t in tickets if t.get("approval_status") == "approved")
    submitted = sum(1 for t in tickets if t.get("rpa_status") == "success")

    template = templates.get_template("recon.html")
    html = template.render(
        request=request,
        report=report,
        tickets=tickets,
        rpa_data=rpa_data,
        total_orders=total_orders,
        auto_pass=decision_dist.get("auto_pass", 0),
        exception_count=decision_dist.get("exception", 0),
        automation_rate=automation_rate,
        exception_dist=exception_dist,
        pending_count=pending,
        approved_count=approved,
        submitted_count=submitted,
        ds_enabled=ds_cfg.enabled,
        ds_model=ds_cfg.model,
    )
    return HTMLResponse(content=html)


# ── Entry point ──────────────────────────────────────────────────────
def run_server(host: str = "127.0.0.1", port: int = 8030) -> None:
    import uvicorn
    log.info(f"Starting Agent+RPA server on {host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server(server_cfg.host, server_cfg.port)
