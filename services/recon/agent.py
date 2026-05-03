from __future__ import annotations

import os
from dataclasses import asdict, dataclass, replace
from typing import Any, Protocol

from services.llm import DeepSeekClient, DeepSeekClientError


@dataclass(frozen=True)
class AgentTraceStep:
    stage: str
    status: str
    source: str
    detail: str


@dataclass(frozen=True)
class ReconAgentAdvice:
    priority: str
    ticket_title: str
    ticket_description: str
    customer_message_draft: str
    review_checklist: list[str]
    source: str = "rule"
    model_summary: str | None = None
    fallback_reason: str | None = None
    trace: list[AgentTraceStep] | None = None


class ToolCallingClient(Protocol):
    config: Any

    def run_tool_call(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_name: str,
        execute_tool: Any,
    ) -> tuple[dict[str, Any], str | None]:
        ...


class DeepSeekReconAdvisor:
    def __init__(self, client: ToolCallingClient | None = None) -> None:
        self.client = client or DeepSeekClient.from_env()

    def enrich_exception(
        self,
        order_id: str,
        exception_type: str,
        risk_level: str,
        reason: str,
        next_action: str,
    ) -> ReconAgentAdvice:
        fallback = _rule_based_enrich_exception(order_id, exception_type, risk_level, reason, next_action)
        trace: list[AgentTraceStep] = []
        model_name = getattr(getattr(self.client, "config", None), "model", "deepseek")

        plan = {
            "focus": "verify data consistency",
            "actions": fallback.review_checklist[:3],
            "escalate_if": "risk high or unresolved mismatch",
        }
        try:
            plan_result, _ = self.client.run_tool_call(
                messages=_planner_messages(order_id, exception_type, risk_level, reason, next_action),
                tools=[_plan_tool_schema()],
                tool_name="plan_recon_handling",
                execute_tool=_validate_plan_args,
            )
            plan = plan_result
            trace.append(AgentTraceStep("planner", "ok", f"deepseek:{model_name}", "Created handling plan via tool call."))
        except Exception as exc:  # noqa: BLE001
            trace.append(AgentTraceStep("planner", "fallback", "rule", f"Planner fallback: {exc}"))

        try:
            draft_messages = _draft_messages(order_id, exception_type, risk_level, reason, next_action, plan)
            tool_result, model_summary = self.client.run_tool_call(
                messages=draft_messages,
                tools=[_draft_ticket_tool_schema()],
                tool_name="draft_recon_ticket",
                execute_tool=lambda args: _validate_llm_ticket_args(args, fallback),
            )
            trace.append(AgentTraceStep("executor", "ok", f"deepseek:{model_name}", "Drafted ticket content via function calling."))
            reviewed = tool_result
            critic_enabled = os.getenv("DEEPSEEK_ENABLE_CRITIC", "0").strip().lower() in {"1", "true", "yes", "on"}
            if critic_enabled:
                try:
                    critic_result, _ = self.client.run_tool_call(
                        messages=_critic_messages(order_id, exception_type, risk_level, reason, next_action, reviewed),
                        tools=[_critic_tool_schema()],
                        tool_name="review_recon_ticket",
                        execute_tool=lambda args: _validate_llm_ticket_args(args, fallback),
                    )
                    reviewed = critic_result
                    trace.append(AgentTraceStep("critic", "ok", f"deepseek:{model_name}", "Reviewed and refined draft via LLM critic."))
                except Exception as exc:  # noqa: BLE001
                    trace.append(AgentTraceStep("critic", "fallback", "local", f"Critic fallback: {exc}"))
                    reviewed = _critic_review(reviewed, fallback=fallback, order_id=order_id)
            else:
                reviewed = _critic_review(reviewed, fallback=fallback, order_id=order_id)
                trace.append(AgentTraceStep("critic", "ok", "local", "Validated and normalized draft output."))
            return ReconAgentAdvice(
                priority=reviewed["priority"],
                ticket_title=reviewed["ticket_title"],
                ticket_description=reviewed["ticket_description"],
                customer_message_draft=reviewed["customer_message_draft"],
                review_checklist=reviewed["review_checklist"],
                source=f"deepseek:{model_name}",
                model_summary=model_summary,
                trace=trace,
            )
        except Exception as exc:  # noqa: BLE001
            trace.append(AgentTraceStep("executor", "fallback", "rule", f"Executor fallback: {exc}"))
            return replace(
                fallback,
                source="rule_fallback",
                fallback_reason=str(exc),
                trace=trace,
            )


def enrich_exception(
    order_id: str,
    exception_type: str,
    risk_level: str,
    reason: str,
    next_action: str,
    *,
    use_llm: bool = False,
    advisor: DeepSeekReconAdvisor | None = None,
) -> ReconAgentAdvice:
    if use_llm:
        try:
            return (advisor or DeepSeekReconAdvisor()).enrich_exception(
                order_id=order_id,
                exception_type=exception_type,
                risk_level=risk_level,
                reason=reason,
                next_action=next_action,
            )
        except (DeepSeekClientError, OSError, TimeoutError, ValueError) as exc:
            fallback = _rule_based_enrich_exception(order_id, exception_type, risk_level, reason, next_action)
            return replace(
                fallback,
                source="rule_fallback",
                fallback_reason=str(exc),
                trace=[AgentTraceStep("agent", "fallback", "rule", str(exc))],
            )

    rule = _rule_based_enrich_exception(order_id, exception_type, risk_level, reason, next_action)
    return replace(rule, trace=[AgentTraceStep("agent", "ok", "rule", "Rule-only mode enabled.")])


def _rule_based_enrich_exception(
    order_id: str,
    exception_type: str,
    risk_level: str,
    reason: str,
    next_action: str,
) -> ReconAgentAdvice:
    priority = "P3"
    if risk_level == "high":
        priority = "P1"
    elif risk_level == "medium":
        priority = "P2"

    checklist_map = {
        "amount_mismatch": [
            "Compare order amount with payment amount and promotion adjustments.",
            "Check whether the payment was split, partially paid, or refunded.",
            "Confirm whether discounts or manual adjustments were synced correctly.",
        ],
        "paid_but_closed": [
            "Verify why the order was closed after payment succeeded.",
            "Check whether the payment callback was delayed or duplicated.",
            "Decide whether the order should be re-opened, shipped, or refunded.",
        ],
        "missing_payment_record": [
            "Check whether the payment sync job failed.",
            "Validate order status update events from the payment gateway.",
            "Manually pull the latest payment transaction for this order.",
        ],
        "missing_logistics_record": [
            "Confirm whether the warehouse system returned a tracking number.",
            "Check logistics callback logs for delivery status updates.",
            "Manually add or refresh the logistics record if needed.",
        ],
        "signed_without_pay": [
            "Verify whether the order was signed before payment confirmation.",
            "Check logistics status callbacks and payment gateway records.",
            "Escalate to finance before any refund or re-shipment decision.",
        ],
        "timeout_not_signed": [
            "Check carrier tracking details for delivery timeout.",
            "Confirm whether the customer has received the package.",
            "Escalate to logistics support if timeout remains unresolved.",
        ],
        "over_refund": [
            "Compare refund amount with original paid amount.",
            "Check whether multiple refund requests were submitted.",
            "Hold the order for finance review before further processing.",
        ],
    }
    checklist = checklist_map.get(
        exception_type,
        [
            "Review the source order, payment, and logistics records.",
            "Confirm the exception type and risk level.",
            "Add a manual handling note before closing the ticket.",
        ],
    )

    title = f"[{priority}] Order exception {exception_type} - {order_id}"
    description = (
        f"Order ID: {order_id}\n"
        f"Exception type: {exception_type}\n"
        f"Risk level: {risk_level}\n"
        f"Reason: {reason}\n"
        f"Suggested action: {next_action}\n"
    )
    customer_message = (
        f"Hello, order {order_id} has a reconciliation exception "
        f"({exception_type}). We are reviewing it and will update you once "
        "there is progress."
    )
    return ReconAgentAdvice(
        priority=priority,
        ticket_title=title,
        ticket_description=description,
        customer_message_draft=customer_message,
        review_checklist=checklist,
    )


def _planner_messages(order_id: str, exception_type: str, risk_level: str, reason: str, next_action: str) -> list[dict[str, Any]]:
    return [
        {
            "role": "system",
            "content": "Plan handling steps for ecommerce reconciliation exceptions. Keep it short and operational.",
        },
        {
            "role": "user",
            "content": (
                f"Order ID: {order_id}\n"
                f"Exception type: {exception_type}\n"
                f"Risk level: {risk_level}\n"
                f"Reason: {reason}\n"
                f"Suggested action: {next_action}"
            ),
        },
    ]


def _draft_messages(
    order_id: str,
    exception_type: str,
    risk_level: str,
    reason: str,
    next_action: str,
    plan: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        {
            "role": "system",
            "content": (
                "You are an ecommerce operations reconciliation assistant. "
                "Use tool output schema strictly. Be concise, auditable, and factual."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Order ID: {order_id}\n"
                f"Exception type: {exception_type}\n"
                f"Risk level: {risk_level}\n"
                f"Reason: {reason}\n"
                f"Suggested action: {next_action}\n"
                f"Handling plan: {jsonable(plan)}\n\n"
                "Draft ticket title, description, customer message, and checklist."
            ),
        },
    ]


def _critic_messages(
    order_id: str,
    exception_type: str,
    risk_level: str,
    reason: str,
    next_action: str,
    draft: dict[str, Any],
) -> list[dict[str, Any]]:
    return [
        {
            "role": "system",
            "content": "You are a strict quality reviewer for ticket drafts. Keep output concise and actionable.",
        },
        {
            "role": "user",
            "content": (
                f"Order ID: {order_id}\n"
                f"Exception type: {exception_type}\n"
                f"Risk level: {risk_level}\n"
                f"Reason: {reason}\n"
                f"Suggested action: {next_action}\n"
                f"Draft ticket: {jsonable(draft)}\n\n"
                "Review and return an improved ticket in the same schema."
            ),
        },
    ]


def _plan_tool_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "plan_recon_handling",
            "description": "Create a concise handling plan for this reconciliation exception.",
            "parameters": {
                "type": "object",
                "properties": {
                    "focus": {"type": "string"},
                    "actions": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 5},
                    "escalate_if": {"type": "string"},
                },
                "required": ["focus", "actions", "escalate_if"],
            },
        },
    }


def _draft_ticket_tool_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "draft_recon_ticket",
            "description": "Draft a structured ecommerce reconciliation exception ticket.",
            "parameters": {
                "type": "object",
                "properties": {
                    "priority": {"type": "string", "enum": ["P1", "P2", "P3"]},
                    "ticket_title": {"type": "string"},
                    "ticket_description": {"type": "string"},
                    "customer_message_draft": {"type": "string"},
                    "review_checklist": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
                },
                "required": [
                    "priority",
                    "ticket_title",
                    "ticket_description",
                    "customer_message_draft",
                    "review_checklist",
                ],
            },
        },
    }


def _critic_tool_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": "review_recon_ticket",
            "description": "Review and improve a drafted reconciliation ticket while preserving factual accuracy.",
            "parameters": {
                "type": "object",
                "properties": {
                    "priority": {"type": "string", "enum": ["P1", "P2", "P3"]},
                    "ticket_title": {"type": "string"},
                    "ticket_description": {"type": "string"},
                    "customer_message_draft": {"type": "string"},
                    "review_checklist": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5},
                },
                "required": [
                    "priority",
                    "ticket_title",
                    "ticket_description",
                    "customer_message_draft",
                    "review_checklist",
                ],
            },
        },
    }


def _validate_plan_args(args: dict[str, Any]) -> dict[str, Any]:
    focus = str(args.get("focus", "")).strip() or "verify data consistency"
    raw_actions = args.get("actions")
    actions = [str(x).strip() for x in raw_actions if str(x).strip()] if isinstance(raw_actions, list) else []
    if len(actions) < 2:
        actions = ["Confirm source records", "Check payment and logistics consistency"]
    actions = actions[:5]
    escalate_if = str(args.get("escalate_if", "")).strip() or "high risk or unresolved mismatch"
    return {"focus": focus[:120], "actions": actions, "escalate_if": escalate_if[:200]}


def _validate_llm_ticket_args(args: dict[str, Any], fallback: ReconAgentAdvice) -> dict[str, Any]:
    priority = args.get("priority")
    if priority not in {"P1", "P2", "P3"}:
        priority = fallback.priority

    title = _clean_text(args.get("ticket_title"), fallback.ticket_title)
    description = _clean_text(args.get("ticket_description"), fallback.ticket_description)
    customer_message = _clean_text(args.get("customer_message_draft"), fallback.customer_message_draft)

    raw_checklist = args.get("review_checklist")
    checklist = [str(item).strip() for item in raw_checklist if str(item).strip()] if isinstance(raw_checklist, list) else []
    if len(checklist) < 3:
        checklist = fallback.review_checklist
    checklist = checklist[:5]

    return {
        "priority": priority,
        "ticket_title": title[:180],
        "ticket_description": description[:1200],
        "customer_message_draft": customer_message[:500],
        "review_checklist": checklist,
    }


def _critic_review(candidate: dict[str, Any], fallback: ReconAgentAdvice, order_id: str) -> dict[str, Any]:
    reviewed = dict(candidate)
    if order_id not in reviewed.get("ticket_title", ""):
        reviewed["ticket_title"] = f"{reviewed.get('ticket_title', '').strip()} - {order_id}".strip(" -")
    if "Order ID:" not in reviewed.get("ticket_description", ""):
        reviewed["ticket_description"] = f"Order ID: {order_id}\n{reviewed.get('ticket_description', '')}".strip()
    if len(reviewed.get("review_checklist", [])) < 3:
        reviewed["review_checklist"] = fallback.review_checklist
    return _validate_llm_ticket_args(reviewed, fallback)


def _clean_text(value: Any, fallback: str) -> str:
    if not isinstance(value, str):
        return fallback
    cleaned = value.strip()
    return cleaned or fallback


def jsonable(obj: Any) -> str:
    try:
        return str(obj)
    except Exception:  # noqa: BLE001
        return "{}"


def trace_to_json(trace: list[AgentTraceStep] | None) -> list[dict[str, Any]]:
    if not trace:
        return []
    return [asdict(step) for step in trace]
