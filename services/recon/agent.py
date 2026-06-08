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
    handling_plan: dict[str, Any] | None = None
    sop_reference: list[str] | None = None
    planned_tools: list[str] | None = None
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
        *,
        max_tokens: int | None = None,
        temperature: float = 0.2,
        include_summary: bool = True,
        summary_max_tokens: int | None = None,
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
        cost_mode = _llm_cost_mode()

        default_plan = _default_agent_plan(exception_type, risk_level, reason, next_action)
        plan = default_plan
        try:
            plan_result, _ = self.client.run_tool_call(
                messages=_planner_messages(order_id, exception_type, risk_level, reason, next_action),
                tools=[_plan_tool_schema()],
                tool_name="plan_recon_handling",
                execute_tool=_validate_plan_args,
                max_tokens=_llm_token_budget("DEEPSEEK_PLAN_MAX_TOKENS", low=360, standard=700),
                include_summary=False,
            )
            plan = _merge_agent_plan(plan_result, default_plan)
            trace.append(
                AgentTraceStep(
                    "planner",
                    "ok",
                    f"deepseek:{model_name}",
                    f"Created handling plan via tool call. cost_mode={cost_mode}",
                )
            )
        except Exception as exc:  # noqa: BLE001
            trace.append(AgentTraceStep("planner", "fallback", "rule", f"Planner fallback: {exc}"))

        try:
            draft_messages = _draft_messages(order_id, exception_type, risk_level, reason, next_action, plan)
            tool_result, model_summary = self.client.run_tool_call(
                messages=draft_messages,
                tools=[_draft_ticket_tool_schema()],
                tool_name="draft_recon_ticket",
                execute_tool=lambda args: _validate_llm_ticket_args(args, fallback),
                max_tokens=_llm_token_budget("DEEPSEEK_DRAFT_MAX_TOKENS", low=650, standard=900),
                include_summary=_llm_include_model_summary(),
                summary_max_tokens=_llm_token_budget("DEEPSEEK_SUMMARY_MAX_TOKENS", low=180, standard=300),
            )
            trace.append(
                AgentTraceStep(
                    "executor",
                    "ok",
                    f"deepseek:{model_name}",
                    f"Drafted ticket content via function calling. cost_mode={cost_mode}",
                )
            )
            reviewed = tool_result
            critic_mode = _llm_critic_mode()
            if _llm_should_use_critic(critic_mode, risk_level, reviewed["priority"]):
                try:
                    critic_result, _ = self.client.run_tool_call(
                        messages=_critic_messages(order_id, exception_type, risk_level, reason, next_action, reviewed),
                        tools=[_critic_tool_schema()],
                        tool_name="review_recon_ticket",
                        execute_tool=lambda args: _validate_llm_ticket_args(args, fallback),
                        max_tokens=_llm_token_budget("DEEPSEEK_CRITIC_MAX_TOKENS", low=500, standard=800),
                        include_summary=False,
                    )
                    reviewed = critic_result
                    trace.append(
                        AgentTraceStep(
                            "critic",
                            "ok",
                            f"deepseek:{model_name}",
                            f"Reviewed and refined draft via LLM critic. critic_mode={critic_mode}",
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    trace.append(AgentTraceStep("critic", "fallback", "local", f"Critic fallback: {exc}"))
                    reviewed = _critic_review(reviewed, fallback=fallback, order_id=order_id)
            else:
                reviewed = _critic_review(reviewed, fallback=fallback, order_id=order_id)
                trace.append(AgentTraceStep("critic", "ok", "local", f"Validated and normalized draft output. critic_mode={critic_mode}"))
            return ReconAgentAdvice(
                priority=reviewed["priority"],
                ticket_title=reviewed["ticket_title"],
                ticket_description=reviewed["ticket_description"],
                customer_message_draft=reviewed["customer_message_draft"],
                review_checklist=reviewed["review_checklist"],
                source=f"deepseek:{model_name}",
                model_summary=model_summary,
                handling_plan=plan,
                sop_reference=_list_field(plan.get("sop_reference")),
                planned_tools=_list_field(plan.get("tool_sequence")),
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


def _llm_cost_mode() -> str:
    # Check env var first (supports test patching), then fall back to config
    value = os.getenv("DEEPSEEK_COST_MODE", os.getenv("LLM_COST_MODE", "")).strip().lower()
    if value:
        return value
    from services.core.config import deepseek as ds_cfg
    return ds_cfg.cost_mode or "balanced"


def _llm_is_low_cost() -> bool:
    return _llm_cost_mode() in {"low", "cheap", "economy", "budget", "save"}


def _llm_include_model_summary() -> bool:
    # Check env var first (supports test patching), then fall back to config
    value = os.getenv("DEEPSEEK_INCLUDE_MODEL_SUMMARY", "").strip().lower()
    if value:
        return value in {"1", "true", "yes", "on"}
    from services.core.config import deepseek as ds_cfg
    return ds_cfg.include_model_summary


def _llm_critic_mode() -> str:
    # Check env var first (supports test patching), then fall back to config
    explicit_mode = os.getenv("DEEPSEEK_CRITIC_MODE", "").strip().lower()
    enabled = os.getenv("DEEPSEEK_ENABLE_CRITIC", "auto").strip().lower()
    if enabled in {"1", "true", "yes", "on"}:
        return "always"
    if explicit_mode:
        return explicit_mode
    if enabled in {"0", "false", "no", "off"}:
        return "off"
    from services.core.config import deepseek as ds_cfg
    return ds_cfg.critic_mode or "off"


def _llm_should_use_critic(critic_mode: str, risk_level: str, priority: str) -> bool:
    normalized_risk = str(risk_level).strip().lower()
    normalized_priority = str(priority).strip().upper()
    if critic_mode in {"always", "all", "on"}:
        return True
    if critic_mode in {"high_risk", "p1", "auto"}:
        return normalized_risk == "high" or normalized_priority == "P1"
    return False


def _llm_token_budget(name: str, *, low: int, standard: int) -> int:
    from services.core.config import deepseek as ds_cfg
    # Map env var names to config fields
    budget_map = {
        "DEEPSEEK_PLAN_MAX_TOKENS": ds_cfg.plan_max_tokens,
        "DEEPSEEK_DRAFT_MAX_TOKENS": ds_cfg.draft_max_tokens,
        "DEEPSEEK_SUMMARY_MAX_TOKENS": ds_cfg.summary_max_tokens,
        "DEEPSEEK_CRITIC_MAX_TOKENS": ds_cfg.critic_max_tokens,
    }
    configured = budget_map.get(name, 0)
    if configured > 0:
        return configured
    return low if _llm_is_low_cost() else standard


def _default_agent_plan(exception_type: str, risk_level: str, reason: str, next_action: str) -> dict[str, Any]:
    sop_reference = _sop_reference(exception_type)
    tool_sequence = [
        "read_reconciliation_result",
        "plan_recon_handling",
        "draft_recon_ticket",
        "human_approval_gate",
    ]
    if next_action in {"create_ticket", "route_for_manual_review"}:
        tool_sequence.append("selenium_ticket_submitter")

    return {
        "focus": _plan_focus(exception_type, risk_level, reason),
        "actions": _plan_actions(exception_type),
        "escalate_if": _escalation_rule(exception_type, risk_level),
        "sop_reference": sop_reference,
        "tool_sequence": tool_sequence,
    }


def _merge_agent_plan(candidate: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    plan = dict(fallback)
    focus = _clean_text(candidate.get("focus"), str(fallback.get("focus", "")))
    escalate_if = _clean_text(candidate.get("escalate_if"), str(fallback.get("escalate_if", "")))
    actions = _list_field(candidate.get("actions")) or _list_field(fallback.get("actions"))
    sop_reference = _list_field(candidate.get("sop_reference")) or _list_field(fallback.get("sop_reference"))
    tool_sequence = _list_field(candidate.get("tool_sequence")) or _list_field(fallback.get("tool_sequence"))
    plan.update(
        {
            "focus": focus[:160],
            "actions": actions[:5],
            "escalate_if": escalate_if[:220],
            "sop_reference": sop_reference[:4],
            "tool_sequence": tool_sequence[:6],
        }
    )
    return plan


def _list_field(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _sop_reference(exception_type: str) -> list[str]:
    sop_map = {
        "amount_mismatch": ["SOP-FIN-001 金额差异核查", "SOP-OPS-014 优惠与人工改价复核"],
        "paid_but_closed": ["SOP-PAY-003 支付回调异常处理", "SOP-OPS-021 关闭订单恢复流程"],
        "missing_payment_record": ["SOP-PAY-001 支付流水补拉", "SOP-DATA-006 三方数据同步核验"],
        "missing_logistics_record": ["SOP-WMS-002 物流单号回传异常", "SOP-OPS-008 仓配状态补录"],
        "signed_without_pay": ["SOP-RISK-005 先签收后支付风险拦截", "SOP-FIN-009 财务复核升级"],
        "timeout_not_signed": ["SOP-LOG-004 物流超时跟进", "SOP-CS-012 用户收货状态确认"],
        "over_refund": ["SOP-FIN-007 超额退款拦截", "SOP-RISK-011 退款二次审批"],
    }
    return sop_map.get(exception_type, ["SOP-OPS-000 通用异常订单处理", "SOP-DATA-001 数据一致性核查"])


def _plan_focus(exception_type: str, risk_level: str, reason: str) -> str:
    exception_label = exception_type or "unknown_exception"
    reason_text = reason or "reconciliation exception"
    return f"核查 {exception_label} 的根因，风险等级 {risk_level}，重点确认：{reason_text}"


def _plan_actions(exception_type: str) -> list[str]:
    actions_map = {
        "amount_mismatch": ["比对订单金额、支付金额和优惠调整", "检查是否存在拆单、部分支付或退款", "确认是否需要财务人工复核"],
        "paid_but_closed": ["核对支付成功时间和订单关闭时间", "检查支付回调是否延迟或重复", "判断订单应恢复、退款或转人工处理"],
        "missing_payment_record": ["补拉支付网关流水", "核对支付同步任务是否失败", "确认订单状态是否需要回滚或补录"],
        "missing_logistics_record": ["检查仓储系统是否返回物流单号", "核对物流回调日志", "必要时人工补录物流信息"],
        "signed_without_pay": ["核对签收回调和支付状态", "冻结自动退款或补发动作", "升级财务与风控复核"],
        "timeout_not_signed": ["查询承运商轨迹", "确认用户是否已收货", "超时未解决时升级物流支持"],
        "over_refund": ["比对退款金额和实付金额", "检查是否存在重复退款申请", "提交财务二次审批"],
    }
    return actions_map.get(exception_type, ["复核订单、支付、物流源数据", "确认异常类型与风险等级", "补充人工处理备注后再关闭"])


def _escalation_rule(exception_type: str, risk_level: str) -> str:
    if risk_level == "high":
        return "P1 或高风险单据必须经人工确认后再执行 RPA 提交。"
    if exception_type in {"amount_mismatch", "over_refund", "signed_without_pay"}:
        return "涉及资金或履约风险时升级财务/风控复核。"
    return "若源数据无法自动闭环，升级运营人工处理。"


def _rule_based_enrich_exception(
    order_id: str,
    exception_type: str,
    risk_level: str,
    reason: str,
    next_action: str,
) -> ReconAgentAdvice:
    handling_plan = _default_agent_plan(exception_type, risk_level, reason, next_action)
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
        handling_plan=handling_plan,
        sop_reference=_list_field(handling_plan.get("sop_reference")),
        planned_tools=_list_field(handling_plan.get("tool_sequence")),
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
                    "sop_reference": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 4,
                    },
                    "tool_sequence": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 3,
                        "maxItems": 6,
                    },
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
    sop_reference = _list_field(args.get("sop_reference"))[:4]
    tool_sequence = _list_field(args.get("tool_sequence"))[:6]
    return {
        "focus": focus[:120],
        "actions": actions,
        "escalate_if": escalate_if[:200],
        "sop_reference": sop_reference,
        "tool_sequence": tool_sequence,
    }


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
