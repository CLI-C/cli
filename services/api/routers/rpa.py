"""RPA submission routes: Selenium and Playwright."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from services.core.config import rpa as rpa_cfg, LAST_TICKETS_PATH, LAST_RPA_PATH, SCREENSHOTS_DIR, PROCESSED_DIR
from services.core.logging import get_logger
from services.core.repository import load_json_list, write_json

log = get_logger("api.rpa")
router = APIRouter()


def _ts_name(prefix: str, ext: str = "json") -> str:
    import time
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.{ext}"


@router.post("/api/rpa-submit")
async def api_rpa_submit():
    """Submit approved tickets via RPA (Selenium fallback)."""
    from services.rpa.ticket_submitter import submit_tickets_to_mock_system

    tickets = load_json_list(LAST_TICKETS_PATH)
    approved = [t for t in tickets if t.get("approval_status") == "approved" and t.get("rpa_status") != "success"]

    if not approved:
        return JSONResponse({"message": "No approved tickets to submit", "submitted": 0})

    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    result = submit_tickets_to_mock_system(
        approved,
        base_url=rpa_cfg.mock_ticket_base_url,
        screenshot_dir=str(SCREENSHOTS_DIR),
        username=rpa_cfg.mock_ticket_username,
        password=rpa_cfg.mock_ticket_password,
    )

    for rpa_result in result.get("results", []):
        order_id = rpa_result.get("order_id")
        for ticket in tickets:
            if ticket.get("order_id") == order_id:
                ticket["rpa_status"] = rpa_result.get("status")
                ticket["external_ticket_no"] = rpa_result.get("external_ticket_no")
                ticket["rpa_elapsed_ms"] = rpa_result.get("elapsed_ms")

    write_json(LAST_TICKETS_PATH, tickets)
    ts_path = PROCESSED_DIR / _ts_name("recon_rpa")
    write_json(ts_path, result)
    write_json(LAST_RPA_PATH, result)

    log.info(f"RPA submitted: {result.get('success_total', 0)} success, {result.get('failed_total', 0)} failed")
    return JSONResponse(result)


@router.post("/api/ai-rpa-submit")
async def api_ai_rpa_submit():
    """Submit approved tickets via AI browser automation (Playwright)."""
    from services.rpa.ai_browser import submit_tickets_ai

    tickets = load_json_list(LAST_TICKETS_PATH)
    approved = [t for t in tickets if t.get("approval_status") == "approved" and t.get("rpa_status") != "success"]

    if not approved:
        return JSONResponse({"message": "No approved tickets to submit", "submitted": 0})

    try:
        result = await submit_tickets_ai(
            approved,
            base_url=rpa_cfg.mock_ticket_base_url,
            username=rpa_cfg.mock_ticket_username,
            password=rpa_cfg.mock_ticket_password,
            headless=rpa_cfg.headless,
        )
        return JSONResponse({
            "status": result.status,
            "steps_completed": result.steps_completed,
            "total_steps": result.total_steps,
            "screenshots": result.screenshots,
            "duration_ms": result.duration_ms,
            "error": result.error,
        })
    except ImportError:
        raise HTTPException(status_code=503, detail="Playwright not installed. Run: pip install playwright && playwright install")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
