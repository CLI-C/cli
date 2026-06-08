from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import uuid4

from services.llm import deepseek_enabled

from .agent import enrich_exception, trace_to_json


def _ticket_no() -> str:
    return f"TK{datetime.now().strftime('%Y%m%d')}-{uuid4().hex[:8].upper()}"


def dispatch_tickets(report: dict[str, Any], use_llm: bool = False) -> dict[str, Any]:
    tickets: list[dict[str, Any]] = []
    skipped = 0
    for row in report.get("results", []):
        if row.get("decision") != "exception":
            continue
        advice = enrich_exception(
            order_id=row["order_id"],
            exception_type=row.get("exception_type") or "unknown_exception",
            risk_level=row.get("risk_level", "low"),
            reason=row.get("reason", ""),
            next_action=row.get("next_action", "route_for_manual_review"),
            use_llm=use_llm,
        )
        tickets.append(
            {
                "ticket_no": _ticket_no(),
                "order_id": row["order_id"],
                "exception_type": row.get("exception_type"),
                "exception_reason": row.get("reason", ""),
                "suggested_action": row.get("next_action", "route_for_manual_review"),
                "priority": advice.priority,
                "status": "pending_approval",
                "approval_status": "pending",
                "approved_at": None,
                "approved_by": None,
                "approval_note": "",
                "ticket_title": advice.ticket_title,
                "ticket_description": advice.ticket_description,
                "customer_message_draft": advice.customer_message_draft,
                "review_checklist": advice.review_checklist,
                "agent_plan": advice.handling_plan or {},
                "sop_reference": advice.sop_reference or [],
                "planned_tools": advice.planned_tools or [],
                "agent_source": advice.source,
                "model_summary": advice.model_summary,
                "fallback_reason": advice.fallback_reason,
                "agent_trace": trace_to_json(advice.trace),
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        row["agent_advice"] = asdict(advice)
    return {
        "ticket_total": len(tickets),
        "skipped": skipped,
        "agent_mode": "llm_function_calling" if use_llm else "rule_based",
        "tickets": tickets,
    }


def dispatch_tickets_with_env(report: dict[str, Any]) -> dict[str, Any]:
    return dispatch_tickets(report, use_llm=deepseek_enabled())
