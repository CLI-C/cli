"""Reconciliation, dispatch, approval, and rules routes."""
from __future__ import annotations

import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request, UploadFile, File
from fastapi.responses import JSONResponse

from services.core.config import (
    dispatch as dispatch_cfg,
    LAST_REPORT_PATH, LAST_TICKETS_PATH, LAST_RPA_PATH,
    PROCESSED_DIR, SCREENSHOTS_DIR,
)
from services.core.logging import get_logger
from services.core.repository import load_json, load_json_list, write_json

log = get_logger("api.recon")
router = APIRouter()


def _ts_name(prefix: str, ext: str = "json") -> str:
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.{ext}"


@router.post("/api/reconcile")
async def api_reconcile(files: list[UploadFile] = File(...)):
    """Upload CSV files and run reconciliation."""
    from services.recon.ingest import parse_triplet
    from services.recon.reconcile import reconcile
    from services.recon.rules_config import load_rules

    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB per file

    file_dict: dict[str, bytes] = {}
    for f in files:
        content = await f.read()
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(status_code=413, detail=f"File {f.filename} exceeds 10MB limit")
        name = Path(f.filename or "").name.lower()
        file_dict[name] = content

    try:
        orders, payments, logistics, warnings = parse_triplet(file_dict)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

    rules = load_rules()
    report = reconcile(orders, payments, logistics, rules=rules or None)
    if warnings:
        report["data_quality"] = {"warning_count": len(warnings), "warnings": warnings[:50]}

    ts_path = PROCESSED_DIR / _ts_name("recon")
    write_json(ts_path, report)
    write_json(LAST_REPORT_PATH, report)

    for p in (LAST_TICKETS_PATH, LAST_RPA_PATH):
        p.unlink(missing_ok=True)

    log.info(f"Reconciliation complete: {report.get('total_orders', 0)} orders")
    return JSONResponse(report)


@router.get("/api/report")
async def api_report():
    data = load_json(LAST_REPORT_PATH)
    if data is None:
        raise HTTPException(status_code=404, detail="No reconciliation report available")
    return JSONResponse(data)


@router.get("/api/tickets")
async def api_tickets():
    return JSONResponse(load_json_list(LAST_TICKETS_PATH))


@router.get("/api/rpa")
async def api_rpa():
    data = load_json(LAST_RPA_PATH)
    if data is None:
        return JSONResponse({"status": "no_data"})
    return JSONResponse(data)


@router.post("/api/dispatch")
async def api_dispatch():
    """Dispatch exception tickets with agent enrichment."""
    from services.recon.ticketing import dispatch_tickets_with_env
    from services.recon.retry_queue import RetryQueue

    report = load_json(LAST_REPORT_PATH)
    if not report:
        raise HTTPException(status_code=400, detail="No reconciliation report. Run /api/reconcile first.")

    exceptions = [r for r in report.get("results", []) if r.get("decision") == "exception"]
    if not exceptions:
        return JSONResponse({"message": "No exceptions to dispatch", "tickets": []})

    queue = RetryQueue(max_retries=dispatch_cfg.max_retries, timeout_ms=dispatch_cfg.timeout_ms)
    for row in exceptions:
        queue.enqueue(row["order_id"], lambda order_id, row=row, **kw: dispatch_tickets_with_env({"results": [row]}))

    result = queue.process_all(report)

    all_tickets = []
    for dispatch_result in result.get("tickets", []):
        if isinstance(dispatch_result, dict):
            all_tickets.extend(dispatch_result.get("tickets", []))

    ts_path = PROCESSED_DIR / _ts_name("recon_tickets")
    write_json(ts_path, all_tickets)
    write_json(LAST_TICKETS_PATH, all_tickets)

    for ticket in all_tickets:
        for row in report.get("results", []):
            if row.get("order_id") == ticket.get("order_id"):
                row["ticket_no"] = ticket.get("ticket_no")
                row["ticket_status"] = ticket.get("status")
    write_json(LAST_REPORT_PATH, report)

    log.info(f"Dispatched {len(all_tickets)} tickets, {result.get('failed_total', 0)} failed")
    return JSONResponse(result)


@router.post("/api/approve")
async def api_approve(request: Request):
    """Approve tickets for RPA submission."""
    body = await request.json()
    ticket_ids = body.get("ticket_ids", [])
    action = body.get("action", "selected")

    tickets = load_json_list(LAST_TICKETS_PATH)
    if not tickets:
        raise HTTPException(status_code=400, detail="No tickets to approve")

    approved_count = 0
    for ticket in tickets:
        if ticket.get("approval_status") != "pending":
            continue
        if action == "all" or ticket.get("ticket_no") in ticket_ids:
            ticket["approval_status"] = "approved"
            ticket["status"] = "approved"
            ticket["approved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            ticket["approved_by"] = "user"
            approved_count += 1

    write_json(LAST_TICKETS_PATH, tickets)

    report = load_json(LAST_REPORT_PATH)
    if report:
        for ticket in tickets:
            for row in report.get("results", []):
                if row.get("order_id") == ticket.get("order_id"):
                    row["approval_status"] = ticket.get("approval_status")
        write_json(LAST_REPORT_PATH, report)

    return JSONResponse({"approved": approved_count, "total": len(tickets)})


@router.get("/api/rules")
async def api_get_rules():
    """获取当前对账规则配置。"""
    from services.recon.rules_config import load_rules
    rules = load_rules()
    if not rules:
        return {"source": "hardcoded", "rules": []}
    return {"source": "yaml", "rules": [asdict(r) for r in rules]}


@router.put("/api/rules")
async def api_update_rules(request: Request):
    """更新规则配置（写入 YAML）。"""
    import yaml
    from services.recon.rules_config import _RULES_PATH

    body = await request.json()
    rules_data = body.get("rules")
    if not isinstance(rules_data, list):
        raise HTTPException(status_code=400, detail="Expected 'rules' as a list")

    with open(_RULES_PATH, "w", encoding="utf-8") as f:
        yaml.dump({"rules": rules_data}, f, allow_unicode=True, default_flow_style=False)

    return {"status": "ok", "count": len(rules_data)}
