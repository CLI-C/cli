"""Data routes: export, demo, history, trends, audit, alerts."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse

from services.core.config import (
    LAST_REPORT_PATH, LAST_TICKETS_PATH, LAST_RPA_PATH,
    PROCESSED_DIR,
)
from services.core.logging import get_logger
from services.core.repository import load_json, load_json_list, write_json

log = get_logger("api.data")
router = APIRouter()


def _build_csv_response(headers: list[str], rows: list[list], filename: str) -> StreamingResponse:
    import csv, io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _build_xlsx_response(
    sheet_name: str,
    headers: list[str],
    rows: list[list],
    filename: str,
    highlight_col: str | None = None,
    highlight_val: str | None = None,
) -> StreamingResponse:
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name

    header_font = Font(bold=True, size=11)
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_idx, value=h)
        cell.font = header_font

    highlight_fill = PatternFill(start_color="FFCCCC", end_color="FFCCCC", fill_type="solid")
    hl_col_idx = None
    if highlight_col and highlight_col in headers:
        hl_col_idx = headers.index(highlight_col)

    for row_idx, row in enumerate(rows, 2):
        for col_idx, val in enumerate(row, 1):
            ws.cell(row=row_idx, column=col_idx, value=val)
        if hl_col_idx is not None and hl_col_idx < len(row):
            if str(row[hl_col_idx]) == highlight_val:
                for col_idx in range(1, len(headers) + 1):
                    ws.cell(row=row_idx, column=col_idx).fill = highlight_fill

    for col_idx, h in enumerate(headers, 1):
        ws.column_dimensions[chr(64 + col_idx) if col_idx <= 26 else "A"].width = max(len(str(h)) * 1.5, 12)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/api/export/report")
async def api_export_report(format: str = "json"):
    """Export the reconciliation report."""
    report = load_json(LAST_REPORT_PATH)
    if not report:
        raise HTTPException(status_code=404, detail="No report to export")

    headers = ["order_id", "decision", "exception_type", "risk_level", "pay_amount", "logistics_status", "channel"]
    rows = [
        [row.get("order_id"), row.get("decision"), row.get("exception_type", ""),
         row.get("risk_level", ""), row.get("pay_amount", ""), row.get("logistics_status", ""), row.get("channel", "")]
        for row in report.get("results", [])
    ]
    date = time.strftime("%Y%m%d")

    if format == "xlsx":
        return _build_xlsx_response("对账报告", headers, rows, f"recon_report_{date}.xlsx",
                                    highlight_col="decision", highlight_val="exception")

    if format == "csv":
        return _build_csv_response(headers, rows, f"recon_report_{date}.csv")

    return JSONResponse(report)


@router.get("/api/export/tickets")
async def api_export_tickets(format: str = "json"):
    """Export tickets."""
    tickets = load_json_list(LAST_TICKETS_PATH)
    if not tickets:
        raise HTTPException(status_code=404, detail="No tickets to export")

    headers = ["ticket_no", "order_id", "priority", "exception_type", "status", "approval_status", "agent_source"]
    rows = [
        [t.get("ticket_no"), t.get("order_id"), t.get("priority"),
         t.get("exception_type"), t.get("status"), t.get("approval_status"), t.get("agent_source")]
        for t in tickets
    ]
    date = time.strftime("%Y%m%d")

    if format == "xlsx":
        return _build_xlsx_response("异常工单", headers, rows, f"tickets_{date}.xlsx",
                                    highlight_col="status", highlight_val="failed")

    if format == "csv":
        return _build_csv_response(headers, rows, f"tickets_{date}.csv")

    return JSONResponse(tickets)


@router.post("/api/demo/generate")
async def api_demo_generate():
    """Generate sample data and run full pipeline for demo purposes."""
    from services.recon.ingest import parse_triplet
    from services.recon.reconcile import reconcile
    from services.recon.ticketing import dispatch_tickets

    samples_dir = Path(__file__).resolve().parents[3] / "data" / "recon_samples"
    csv_files = {}
    for name in ["orders.csv", "payments.csv", "logistics.csv"]:
        path = samples_dir / name
        if path.exists():
            csv_files[name] = path.read_bytes()

    if len(csv_files) < 3:
        raise HTTPException(status_code=400, detail="Sample CSV files not found in data/recon_samples/")

    orders, payments, logistics, warnings = parse_triplet(csv_files)
    report = reconcile(orders, payments, logistics)
    write_json(LAST_REPORT_PATH, report)

    dispatch_result = dispatch_tickets(report, use_llm=False)
    tickets = dispatch_result.get("tickets", [])
    write_json(LAST_TICKETS_PATH, tickets)

    LAST_RPA_PATH.unlink(missing_ok=True)

    log.info(f"Demo generated: {report['total_orders']} orders, {len(tickets)} tickets")
    return JSONResponse({
        "status": "ok",
        "orders": report["total_orders"],
        "exceptions": report["decision_distribution"].get("exception", 0),
        "tickets": len(tickets),
        "message": "Demo data generated. Refresh the page to see results.",
    })


_TS_RE = re.compile(r"^recon_\d{8}_\d{6}\.json$")


@router.get("/api/history")
async def api_history(limit: int = 20):
    """List past reconciliation runs."""
    history = []
    for path in sorted(PROCESSED_DIR.glob("recon_*.json"), reverse=True):
        if not _TS_RE.match(path.name):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            history.append({
                "file": path.name,
                "timestamp": path.stem.replace("recon_", ""),
                "total_orders": data.get("total_orders", 0),
                "exceptions": data.get("decision_distribution", {}).get("exception", 0),
                "automation_rate": data.get("automation_rate", 0),
                "exception_distribution": data.get("exception_distribution", {}),
            })
        except Exception:
            continue
        if len(history) >= limit:
            break
    return JSONResponse(history)


@router.get("/api/trends")
async def api_trends(limit: int = 30):
    """聚合历史报告，返回趋势数据。"""
    reports = []
    for path in sorted(PROCESSED_DIR.glob("recon_*.json")):
        if not _TS_RE.match(path.name):
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            reports.append({
                "timestamp": path.stem.replace("recon_", ""),
                "total_orders": data.get("total_orders", 0),
                "automation_rate": data.get("automation_rate", 0),
                "exception_distribution": data.get("exception_distribution", {}),
            })
        except Exception:
            continue

    reports = reports[-limit:]

    all_exception_types: set[str] = set()
    for r in reports:
        all_exception_types.update(r["exception_distribution"].keys())

    exception_trends: dict[str, list[int]] = {}
    for et in sorted(all_exception_types):
        exception_trends[et] = [r["exception_distribution"].get(et, 0) for r in reports]

    return {
        "timestamps": [r["timestamp"] for r in reports],
        "total_orders": [r["total_orders"] for r in reports],
        "automation_rates": [r["automation_rate"] for r in reports],
        "exception_trends": exception_trends,
    }


@router.get("/api/audit")
async def api_audit(limit: int = 50):
    """Get recent audit log entries."""
    from services.recon.alert_log import AlertLog
    alert_log = AlertLog()
    entries = alert_log.get_recent_alerts(limit)
    return JSONResponse(entries)


@router.get("/api/alerts")
async def api_alerts(n: int = 50):
    from services.recon.alert_log import AlertLog
    alert_log = AlertLog()
    return JSONResponse(alert_log.get_recent_alerts(n))


@router.get("/api/failed-orders")
async def api_failed_orders():
    from services.recon.retry_queue import RetryQueue
    queue = RetryQueue()
    return JSONResponse(queue.get_failed_orders())
