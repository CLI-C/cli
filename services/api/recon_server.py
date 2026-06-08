"""DEPRECATED: Use services.api.app instead. This module is kept for backward compatibility with tests."""
from __future__ import annotations

import cgi
import json
import os
from datetime import datetime
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse
from uuid import uuid4

from services.llm import deepseek_enabled
from services.recon.alert_log import AlertLog
from services.recon.ingest import parse_triplet_legacy as parse_triplet
from services.recon.reconcile import reconcile
from services.recon.retry_queue import RetryQueue
from services.recon.ticketing import dispatch_tickets_with_env
from services.rpa.ticket_submitter import submit_tickets_to_mock_system


LAST_REPORT = Path("data/processed/recon_latest.json")
LAST_TICKETS = Path("data/processed/recon_latest_tickets.json")
LAST_RPA = Path("data/processed/recon_latest_rpa.json")
MOCK_TICKET_STORE = Path("data/processed/mock_ticket_store.json")
RPA_SCREENSHOT_ROOT = Path("data/processed/rpa_screenshots")
ALERT_LOG = AlertLog()


DECISION_LABELS = {
    "auto_pass": "自动通过",
    "exception": "需人工处理",
}
EXCEPTION_LABELS = {
    "amount_mismatch": "金额不一致",
    "paid_but_closed": "支付成功但订单关闭",
    "missing_payment_record": "缺少支付记录",
    "missing_logistics_record": "缺少物流记录",
    "over_refund": "退款金额异常",
    "signed_without_pay": "已签收但未支付成功",
    "timeout_not_signed": "物流超时未签收",
}
RISK_LABELS = {
    "high": "高风险",
    "medium": "中风险",
    "low": "低风险",
}
REASON_LABELS = {
    "Reconciliation checks passed.": "订单、支付、物流三方校验通过。",
    "Order state requires payment but payment record is missing.": "订单状态要求存在支付记录，但支付流水缺失。",
    "Order state requires logistics but logistics record is missing.": "订单状态要求存在物流记录，但物流流水缺失。",
    "Order amount differs from payment amount.": "订单金额与支付金额不一致。",
    "Refund amount exceeds paid amount.": "退款金额超过实付金额。",
    "Payment succeeded but order is closed.": "支付已成功，但订单状态为已关闭。",
    "Order signed without successful payment.": "订单已签收，但支付未成功。",
    "Shipment timed out without sign-off.": "物流超时，仍未完成签收。",
}
STATUS_LABELS = {
    "open": "待处理",
    "pending_approval": "待人工确认",
    "approved": "已确认",
    "rpa_submitted": "RPA 已提交",
    "rpa_failed": "RPA 失败",
    "failed": "失败",
    "success": "成功",
    "ok": "成功",
}
APPROVAL_LABELS = {
    "pending": "待确认",
    "approved": "已确认",
    "submitted": "已提交",
}
AGENT_SOURCE_LABELS = {
    "rule": "规则引擎",
    "rule_fallback": "规则兜底",
    "llm": "LLM Agent",
    "deepseek": "DeepSeek Agent",
}
AGENT_MODE_LABELS = {
    "rule_based": "规则模式",
    "llm_function_calling": "LLM Function Calling",
}
TRACE_STAGE_LABELS = {
    "agent": "Agent",
    "planner": "任务规划",
    "executor": "工具执行",
    "critic": "结果评审",
}
TRACE_STATUS_LABELS = {
    "ok": "成功",
    "fallback": "兜底",
    "failed": "失败",
    "error": "异常",
}


def _label(mapping: dict[str, str], value: Any, empty: str = "-") -> str:
    if value in (None, ""):
        return empty
    text = str(value)
    return mapping.get(text, text)


def _format_trace(trace: list[dict[str, Any]]) -> str:
    if not trace:
        return "-"
    parts = []
    for step in trace[:6]:
        stage = _label(TRACE_STAGE_LABELS, step.get("stage"))
        status = _label(TRACE_STATUS_LABELS, step.get("status"))
        parts.append(f"{stage}:{status}")
    return " -> ".join(parts)


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _safe_unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError:
        return default
    return parsed if parsed >= 0 else default


def _mock_ticket_no() -> str:
    return f"RPA-{datetime.now().strftime('%Y%m%d')}-{uuid4().hex[:6].upper()}"


def _append_mock_ticket(form: dict[str, str]) -> dict[str, Any]:
    ticket = {
        "external_ticket_no": _mock_ticket_no(),
        "order_id": form.get("order_id", ""),
        "exception_type": form.get("exception_type", ""),
        "priority": form.get("priority", ""),
        "title": form.get("title", ""),
        "description": form.get("description", ""),
        "agent_source": form.get("agent_source", ""),
        "status": "open",
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    tickets = _load_json_list(MOCK_TICKET_STORE)
    tickets.insert(0, ticket)
    _write_json(MOCK_TICKET_STORE, tickets[:500])
    return ticket


def _apply_rpa_outcomes(
    ticket_result: dict[str, Any],
    report: dict[str, Any] | None,
    rpa_result: dict[str, Any],
) -> None:
    by_source_ticket = {item.get("source_ticket_no"): item for item in rpa_result.get("results", [])}
    by_order = {item.get("order_id"): item for item in rpa_result.get("results", [])}

    for ticket in ticket_result.get("tickets", []):
        outcome = by_source_ticket.get(ticket.get("ticket_no")) or by_order.get(ticket.get("order_id"))
        if not outcome:
            continue
        ticket["rpa_status"] = outcome.get("status")
        ticket["external_ticket_no"] = outcome.get("external_ticket_no")
        ticket["rpa_elapsed_ms"] = outcome.get("elapsed_ms")
        ticket["rpa_error"] = outcome.get("error")
        ticket["rpa_screenshot_path"] = outcome.get("screenshot_path")
        ticket["rpa_trace"] = outcome.get("trace", [])
        if outcome.get("status") == "success":
            ticket["status"] = "rpa_submitted"
            ticket["approval_status"] = "submitted"
        else:
            ticket["status"] = "rpa_failed"

    if not report:
        return
    rows = {row.get("order_id"): row for row in report.get("results", [])}
    for outcome in rpa_result.get("results", []):
        row = rows.get(outcome.get("order_id"))
        if not row:
            continue
        row["rpa_status"] = outcome.get("status")
        row["external_ticket_no"] = outcome.get("external_ticket_no")
        row["rpa_error"] = outcome.get("error")


def _approval_counts(ticket_result: dict[str, Any] | None) -> dict[str, int]:
    tickets = ticket_result.get("tickets", []) if ticket_result else []
    pending = sum(1 for ticket in tickets if ticket.get("approval_status", "pending") == "pending")
    approved = sum(1 for ticket in tickets if ticket.get("approval_status") in {"approved", "submitted"})
    submitted = sum(1 for ticket in tickets if ticket.get("approval_status") == "submitted")
    return {"pending": pending, "approved": approved, "submitted": submitted}


def _approved_tickets(ticket_result: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        ticket
        for ticket in ticket_result.get("tickets", [])
        if ticket.get("approval_status") == "approved" and ticket.get("rpa_status") != "success"
    ]


def _approve_tickets(ticket_result: dict[str, Any], ticket_nos: set[str], approved_by: str = "ops_user") -> int:
    approved = 0
    now = datetime.now().isoformat(timespec="seconds")
    for ticket in ticket_result.get("tickets", []):
        if ticket.get("ticket_no") not in ticket_nos:
            continue
        if ticket.get("approval_status") == "submitted":
            continue
        ticket["approval_status"] = "approved"
        ticket["status"] = "approved"
        ticket["approved_at"] = now
        ticket["approved_by"] = approved_by
        ticket["approval_note"] = "人工确认 Agent 处理计划后允许执行 RPA。"
        approved += 1
    return approved


def _sync_report_approval(report: dict[str, Any] | None, ticket_result: dict[str, Any]) -> None:
    if not report:
        return
    by_order = {ticket.get("order_id"): ticket for ticket in ticket_result.get("tickets", [])}
    for row in report.get("results", []):
        ticket = by_order.get(row.get("order_id"))
        if not ticket:
            continue
        row["approval_status"] = ticket.get("approval_status")
        row["approved_at"] = ticket.get("approved_at")
        row["approved_by"] = ticket.get("approved_by")


def _html_list(items: list[str], *, limit: int = 5) -> str:
    if not items:
        return "<li class='muted'>暂无</li>"
    return "".join(f"<li>{escape(str(item))}</li>" for item in items[:limit])


def _render_approval_panel(ticket_result: dict[str, Any] | None) -> str:
    if not ticket_result or not ticket_result.get("tickets"):
        return ""

    counts = _approval_counts(ticket_result)
    cards = ""
    for ticket in ticket_result.get("tickets", [])[:20]:
        approval_status = str(ticket.get("approval_status", "pending"))
        is_pending = approval_status == "pending"
        plan = ticket.get("agent_plan") if isinstance(ticket.get("agent_plan"), dict) else {}
        actions = _html_list([str(item) for item in (plan.get("actions") or ticket.get("review_checklist") or [])])
        sop_reference = _html_list([str(item) for item in (ticket.get("sop_reference") or plan.get("sop_reference") or [])], limit=4)
        planned_tools = _html_list([str(item) for item in (ticket.get("planned_tools") or plan.get("tool_sequence") or [])], limit=6)
        reason = _label(REASON_LABELS, ticket.get("exception_reason") or "")
        focus = str(plan.get("focus") or "Agent 已生成处理计划，等待人工确认。")
        escalate_if = str(plan.get("escalate_if") or "异常无法自动闭环时升级人工处理。")
        checkbox = (
            f"<label class='approval-check'><input type='checkbox' name='ticket_no' value='{escape(str(ticket.get('ticket_no', '')))}' /> 确认此工单</label>"
            if is_pending
            else f"<span class='badge badge-pass'>{escape(_label(APPROVAL_LABELS, approval_status))}</span>"
        )
        cards += f"""
        <article class="approval-card {'pending' if is_pending else 'approved'}">
          <div class="approval-top">
            <div>
              <b>{escape(str(ticket.get('order_id', '-')))}</b>
              <span>{escape(_label(EXCEPTION_LABELS, ticket.get('exception_type')))}</span>
            </div>
            <span class="badge {'badge-pri-high' if ticket.get('priority') == 'P1' else 'badge-pri-mid'}">{escape(str(ticket.get('priority', '-')))}</span>
          </div>
          <p class="approval-focus">{escape(focus)}</p>
          <div class="approval-meta"><b>异常原因：</b>{escape(reason)}</div>
          <div class="approval-cols">
            <div><h4>处理步骤</h4><ul>{actions}</ul></div>
            <div><h4>参考 SOP</h4><ul>{sop_reference}</ul></div>
            <div><h4>计划调用工具</h4><ul>{planned_tools}</ul></div>
          </div>
          <div class="approval-foot">
            <span title="{escape(escalate_if)}">升级规则：{escape(escalate_if)}</span>
            {checkbox}
          </div>
        </article>
        """

    return f"""
    <form id="approval-gate" class="approval-panel" method="post" action="/approve-tickets">
      <div class="approval-summary">
        <div>
          <h3>Agent 处理计划确认</h3>
          <p>先由 Agent 输出计划、SOP 和工具清单，人工确认后才允许 Selenium RPA 提交到 Mock 工单系统。</p>
        </div>
        <div class="approval-stats">
          <span>待确认 <b>{counts['pending']}</b></span>
          <span>已确认 <b>{counts['approved']}</b></span>
          <span>已提交 <b>{counts['submitted']}</b></span>
        </div>
      </div>
      <div class="approval-grid">{cards}</div>
      <div class="confirm-bar">
        <button class="btn" type="submit" name="approval_action" value="selected">确认选中工单</button>
        <button class="btn btn-secondary" type="submit" name="approval_action" value="all">一键确认全部待处理工单</button>
      </div>
    </form>
    """


def _dispatch_single_ticket(row: dict[str, Any] | None = None, **_: Any) -> dict[str, Any]:
    if row is None:
        raise RuntimeError("report row not found")
    result = dispatch_tickets_with_env({"results": [row]})
    tickets = result.get("tickets", [])
    if not tickets:
        raise RuntimeError("ticket dispatch returned no ticket")
    return tickets[0]


def _apply_ticket_outcomes(
    report: dict[str, Any],
    tickets: list[dict[str, Any]],
    failed: list[dict[str, Any]],
) -> None:
    rows = {row.get("order_id"): row for row in report.get("results", [])}
    for ticket in tickets:
        row = rows.get(ticket.get("order_id"))
        if not row:
            continue
        row["ticket_no"] = ticket.get("ticket_no")
        row["ticket_status"] = ticket.get("status", "open")
        row["ticket_retry_count"] = ticket.get("retry_count", 0)

    for failure in failed:
        row = rows.get(failure.get("order_id"))
        if not row:
            continue
        row["ticket_failure_reason"] = failure.get("failure_reason")
        row["ticket_retry_count"] = failure.get("retry_count", 0)
        row["ticket_status"] = "failed"


def _longest_failure_streak(report: dict[str, Any], failed_order_ids: set[str]) -> int:
    longest = 0
    current = 0
    for row in report.get("results", []):
        if row.get("order_id") in failed_order_ids:
            current += 1
            longest = max(longest, current)
            continue
        current = 0
    return longest


def render_page(
    message: str = "",
    report: dict | None = None,
    ticket_result: dict | None = None,
    rpa_result: dict | None = None,
) -> str:
    total_orders = 0
    auto_pass = 0
    exceptions = 0
    automation_rate_pct = 0.0
    rows = ""
    message_html = escape(message)
    message_block = f"<div class='msg'>{message_html}</div>" if message_html else ""
    report_state = "已有对账结果" if report else "等待数据上传"
    ticket_state = "已生成异常工单" if ticket_result else "待生成异常工单"
    rpa_state = "RPA 已执行" if rpa_result else "待执行 RPA"
    ticket_items = ticket_result.get("tickets", []) if ticket_result else []
    approval_counts = _approval_counts(ticket_result)
    rpa_ready_total = len(_approved_tickets(ticket_result)) if ticket_result else 0
    has_pending_approval = approval_counts["pending"] > 0
    dispatch_disabled = not report
    rpa_disabled = rpa_ready_total <= 0
    dispatch_button_text = "重新生成异常工单" if ticket_result else "生成异常工单"
    dispatch_button_attrs = "disabled" if dispatch_disabled else ""
    rpa_button_attrs = "disabled" if rpa_disabled else ""
    dispatch_state = (
        "请先上传并完成对账。"
        if dispatch_disabled
        else (
            "已存在工单，重新生成会再次调用 Agent。"
            if ticket_result
            else "将调用 Agent 生成异常工单，DeepSeek 慢时可能等待几十秒。"
        )
    )
    if rpa_ready_total:
        rpa_state_hint = f"当前可执行 {rpa_ready_total} 条已确认工单。"
    elif ticket_result and not ticket_items:
        rpa_state_hint = "当前没有可确认工单，请先重新生成异常工单。"
    elif has_pending_approval:
        rpa_state_hint = "当前可执行 0 条，请先在下方确认 Agent 处理计划。"
    else:
        rpa_state_hint = "当前没有可执行工单，请检查工单状态或重新生成。"
    if report:
        d = report["decision_distribution"]
        total_orders = int(report["total_orders"])
        auto_pass = int(d.get("auto_pass", 0))
        exceptions = int(d.get("exception", 0))
        automation_rate_pct = float(report["automation_rate"]) * 100
        for row in report["results"][:200]:
            decision_class = "badge-pass" if row["decision"] == "auto_pass" else "badge-exception"
            decision_label = _label(DECISION_LABELS, row.get("decision"))
            exception_label = _label(EXCEPTION_LABELS, row.get("exception_type"))
            risk_label = _label(RISK_LABELS, row.get("risk_level"))
            reason_label = _label(REASON_LABELS, row.get("reason"))
            rows += (
                "<tr>"
                f"<td>{escape(str(row['order_id']))}</td>"
                f"<td><span class='badge {decision_class}' title='{escape(str(row.get('decision')))}'>{escape(decision_label)}</span></td>"
                f"<td title='{escape(str(row.get('exception_type') or ''))}'>{escape(exception_label)}</td>"
                f"<td title='{escape(str(row.get('risk_level')))}'>{escape(risk_label)}</td>"
                f"<td>{escape(reason_label)}</td>"
                "</tr>"
            )
    if not rows:
        rows = "<tr><td class='empty' colspan='5'>暂无对账结果，请先上传三份 CSV 文件并开始对账。</td></tr>"

    approval_panel = _render_approval_panel(ticket_result)
    tickets_html = "<p class='empty-text'>暂无工单生成结果，请先完成对账后再生成异常工单。</p>"
    if ticket_result:
        ticket_rows = ""
        for t in ticket_result.get("tickets", [])[:200]:
            priority_class = "badge-pri-high" if t["priority"] == "P1" else ("badge-pri-mid" if t["priority"] == "P2" else "badge-pri-low")
            trace = t.get("agent_trace") or []
            trace_summary = _format_trace(trace)
            fallback_reason = t.get("fallback_reason") or "无兜底原因"
            agent_source = _label(AGENT_SOURCE_LABELS, t.get("agent_source"))
            status_label = _label(STATUS_LABELS, t.get("status"))
            approval_status = str(t.get("approval_status", "pending"))
            approval_class = "badge-pri-mid" if approval_status == "pending" else "badge-pass"
            ticket_rows += (
                "<tr>"
                f"<td>{escape(str(t.get('ticket_no', '-')))}</td>"
                f"<td>{escape(str(t.get('order_id', '-')))}</td>"
                f"<td title='{escape(str(t.get('exception_type') or ''))}'>{escape(_label(EXCEPTION_LABELS, t.get('exception_type')))}</td>"
                f"<td><span class='badge {priority_class}'>{t['priority']}</span></td>"
                f"<td><span class='badge {approval_class}'>{escape(_label(APPROVAL_LABELS, approval_status))}</span></td>"
                f"<td title='{escape(str(t.get('agent_source', '-')))}'>{escape(agent_source)}</td>"
                f"<td title='{escape(fallback_reason)}'>{escape(trace_summary)}</td>"
                f"<td title='{escape(str(t.get('status', '-')))}'>{escape(status_label)}</td>"
                "</tr>"
            )
        if not ticket_rows:
            ticket_rows = "<tr><td class='empty' colspan='8'>暂无异常工单，本次对账没有需要处理的异常。</td></tr>"
        agent_mode = _label(AGENT_MODE_LABELS, ticket_result.get("agent_mode", "unknown"))
        tickets_html = (
            f"<p class='inline-meta'><b>已生成工单：</b> {ticket_result.get('ticket_total', 0)} | "
            f"<b>Agent 模式：</b> {escape(agent_mode)} | "
            f"<b>待确认：</b> {approval_counts['pending']} | <b>已确认：</b> {approval_counts['approved']}</p>"
            "<div class='table-wrap'><table><thead><tr><th>工单号</th><th>订单号</th><th>异常类型</th><th>优先级</th><th>确认状态</th><th>Agent 来源</th><th>执行轨迹</th><th>状态</th></tr></thead>"
            f"<tbody>{ticket_rows}</tbody></table></div>"
        )

    rpa_html = "<p class='empty-text'>暂无 RPA 执行记录，请先生成异常工单，再执行 Selenium 自动录入。</p>"
    if rpa_result:
        rpa_rows = ""
        for item in rpa_result.get("results", [])[:200]:
            status = str(item.get("status", "failed"))
            status_class = "badge-pass" if status == "success" else "badge-exception"
            screenshot_path = item.get("screenshot_path")
            screenshot_html = "-"
            if screenshot_path:
                href = f"/rpa-screenshot?path={quote(str(screenshot_path))}"
                screenshot_html = f"<a href='{href}' target='_blank'>查看截图</a>"
            error = item.get("error") or "-"
            trace = item.get("trace") or []
            trace_summary = " -> ".join(
                f"{_label(TRACE_STAGE_LABELS, step.get('stage'))}:{_label(TRACE_STATUS_LABELS, step.get('status'))}"
                for step in trace[:6]
            ) or "-"
            rpa_rows += (
                "<tr>"
                f"<td>{escape(str(item.get('order_id', '-')))}</td>"
                f"<td>{escape(str(item.get('source_ticket_no', '-')))}</td>"
                f"<td>{escape(str(item.get('external_ticket_no') or '-'))}</td>"
                f"<td><span class='badge {status_class}'>{escape(_label(STATUS_LABELS, status))}</span></td>"
                f"<td>{escape(str(item.get('elapsed_ms', 0)))} ms</td>"
                f"<td>{screenshot_html}</td>"
                f"<td title='{escape(str(error))}'>{escape(trace_summary)}</td>"
                "</tr>"
            )
        if not rpa_rows:
            rpa_rows = "<tr><td class='empty' colspan='7'>暂无 RPA 执行明细。</td></tr>"
        rpa_html = (
            f"<p class='inline-meta'><b>RPA 模式：</b> {escape(str(rpa_result.get('mode', '-')))} | "
            f"<b>成功：</b> {rpa_result.get('success_total', 0)} | "
            f"<b>失败：</b> {rpa_result.get('failed_total', 0)} | "
            f"<b>耗时：</b> {rpa_result.get('duration_ms', 0)} ms</p>"
            "<div class='table-wrap'><table><thead><tr><th>订单号</th><th>Agent 工单号</th><th>Mock 系统工单号</th><th>RPA 状态</th><th>耗时</th><th>截图</th><th>RPA Trace</th></tr></thead>"
            f"<tbody>{rpa_rows}</tbody></table></div>"
        )

    return f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>电商订单对账与 AI 工单助手</title>
<style>
:root {{
  --paper: #f4efe5;
  --paper-2: #ebe2d3;
  --ink: #202124;
  --muted: #68635b;
  --card: #fffaf1;
  --line: #ded2bd;
  --line-strong: #cdbb9e;
  --brand: #b4512b;
  --brand-dark: #74351e;
  --teal: #23636b;
  --danger: #a33a2a;
  --warn: #936311;
  --ok: #3f6b3a;
  --shadow: 0 18px 45px rgba(54, 43, 30, .11);
}}
*{{box-sizing:border-box}}
body{{font-family:"Microsoft YaHei","PingFang SC","Noto Sans SC",sans-serif;margin:0;color:var(--ink);background:
  linear-gradient(90deg, rgba(80,63,40,.045) 1px, transparent 1px),
  linear-gradient(180deg, rgba(80,63,40,.045) 1px, transparent 1px),
  radial-gradient(circle at 14% 6%, rgba(180,81,43,.13), transparent 26%),
  radial-gradient(circle at 88% 12%, rgba(35,99,107,.14), transparent 30%),
  linear-gradient(135deg,var(--paper),var(--paper-2));background-size:28px 28px,28px 28px,auto,auto,auto;min-height:100vh;padding:28px}}
.shell{{max-width:1220px;margin:0 auto;display:grid;gap:16px}}
.topbar{{display:grid;grid-template-columns:minmax(0,1fr) 330px;gap:18px;align-items:stretch;animation:floatIn .42s ease-out both}}
.hero{{background:rgba(255,250,241,.9);border:1px solid var(--line-strong);border-radius:8px;padding:26px 28px;box-shadow:var(--shadow);position:relative;overflow:hidden}}
.hero:before{{content:"";position:absolute;left:0;top:0;bottom:0;width:6px;background:linear-gradient(var(--brand),var(--teal))}}
.eyebrow{{display:inline-flex;align-items:center;gap:8px;color:var(--brand-dark);font-size:12px;font-weight:800;letter-spacing:1.6px;text-transform:uppercase}}
.eyebrow:before{{content:"";width:8px;height:8px;border-radius:50%;background:var(--brand);box-shadow:0 0 0 4px rgba(180,81,43,.12)}}
.hero h1{{margin:12px 0 10px;font-size:30px;line-height:1.15;letter-spacing:-.6px}}
.hero p{{margin:0;max-width:760px;color:var(--muted);font-size:14px;line-height:1.8}}
.system-card{{background:#26312f;color:#f9f3e8;border-radius:8px;padding:18px 18px;box-shadow:var(--shadow);display:flex;flex-direction:column;justify-content:space-between;min-height:154px}}
.system-card .status{{display:flex;align-items:center;gap:8px;color:#d8efe3;font-size:13px;font-weight:700}}
.dot{{width:9px;height:9px;border-radius:50%;background:#79d28f;box-shadow:0 0 0 4px rgba(121,210,143,.16)}}
.system-card strong{{font-size:24px;line-height:1.15;margin-top:18px}}
.system-card span:last-child{{color:#c9c0b1;font-size:12px;line-height:1.7}}
.process{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--line-strong);border:1px solid var(--line-strong);border-radius:8px;overflow:hidden;box-shadow:0 10px 24px rgba(54,43,30,.07);animation:floatIn .48s ease-out both}}
.step{{background:rgba(255,250,241,.88);padding:14px 16px;display:flex;gap:10px;align-items:flex-start}}
.step b{{font-size:12px;color:var(--brand);font-family:Consolas,"Courier New",monospace}}
.step span{{display:block;font-size:14px;font-weight:800}}
.step small{{display:block;margin-top:4px;color:var(--muted);line-height:1.45}}
.metrics{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}}
.metric{{background:rgba(255,250,241,.92);border:1px solid var(--line);border-radius:8px;padding:16px 16px;box-shadow:0 8px 18px rgba(54,43,30,.07);animation:floatIn .52s ease-out both}}
.metric .k{{font-size:13px;color:var(--muted)}}
.metric .v{{font-size:28px;font-weight:900;margin-top:8px;letter-spacing:-.5px}}
.metric small{{display:block;margin-top:6px;color:#8a8174;font-size:12px}}
.panel{{background:rgba(255,250,241,.94);border:1px solid var(--line-strong);border-radius:8px;padding:18px 18px;box-shadow:0 12px 28px rgba(54,43,30,.08);animation:floatIn .56s ease-out both}}
.panel-head{{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:14px}}
.panel h3{{margin:0;font-size:17px;letter-spacing:-.2px}}
.panel-kicker{{font-size:12px;color:var(--muted);font-family:Consolas,"Courier New",monospace}}
.actions{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}}
.action-card{{border:1px solid var(--line);background:#fffdf7;border-radius:8px;padding:14px;min-height:145px}}
.form-title{{margin:0 0 10px;font-size:14px;color:var(--ink);font-weight:800}}
.form-help{{margin:0 0 12px;color:var(--muted);font-size:12px;line-height:1.65}}
.file-input{{width:100%;padding:11px;border:1px dashed var(--line-strong);border-radius:6px;background:#f8f1e5;color:var(--muted)}}
.btn{{height:40px;border:0;background:var(--brand);color:#fff;border-radius:6px;padding:0 16px;cursor:pointer;font-family:"Microsoft YaHei","PingFang SC",sans-serif;font-weight:800;transition:transform .18s ease,box-shadow .18s ease,background .18s ease}}
.btn:hover{{transform:translateY(-1px);background:var(--brand-dark);box-shadow:0 9px 16px rgba(180,81,43,.22)}}
.btn[disabled]{{background:#b9aa97;color:#f7efe3;cursor:not-allowed;box-shadow:none;transform:none;opacity:.72}}
.btn[disabled]:hover{{background:#b9aa97;box-shadow:none;transform:none}}
.btn-secondary{{background:var(--teal)}}
.btn-secondary:hover{{background:#17494f;box-shadow:0 9px 16px rgba(35,99,107,.2)}}
.action-state{{display:block;margin-top:10px;color:var(--muted);font-size:12px;line-height:1.55}}
.action-state.strong{{color:var(--brand-dark);font-weight:800}}
.action-shortcut{{display:inline-block;margin-top:10px;color:var(--teal);font-size:12px;font-weight:900;background:#fffdf8;border:1px solid var(--teal);border-radius:5px;padding:2px 5px;cursor:pointer;font-family:inherit}}
.action-shortcut:hover{{background:#e9f4f1}}
.is-submitting .action-state:after{{content:" 正在处理，请不要重复点击。";color:var(--brand-dark);font-weight:900}}
.msg{{border-left:4px solid var(--brand);background:#fff3df;color:var(--brand-dark);font-weight:700;font-size:13px;margin-top:14px;padding:10px 12px;border-radius:5px}}
.approval-panel{{border:1px solid var(--line);background:#fffdf7;border-radius:8px;padding:14px;margin:0 0 14px;scroll-margin-top:18px}}
.approval-panel.focus-pulse{{animation:approvalPulse 1.2s ease-out 1}}
.approval-summary{{display:flex;justify-content:space-between;gap:12px;align-items:flex-start;margin-bottom:12px}}
.approval-summary h3{{margin:0 0 6px;font-size:16px}}
.approval-summary p{{margin:0;color:var(--muted);font-size:12px;line-height:1.65}}
.approval-stats{{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end}}
.approval-stats span{{background:#efe4d1;border:1px solid var(--line-strong);border-radius:6px;padding:8px 10px;color:#514532;font-size:12px}}
.approval-stats b{{font-size:16px;color:var(--brand-dark)}}
.approval-grid{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}}
.approval-card{{border:1px solid var(--line);background:#fff9ee;border-radius:8px;padding:12px;box-shadow:0 8px 18px rgba(54,43,30,.05)}}
.approval-card.pending{{border-color:#d6b98b;background:#fff7e8}}
.approval-card.approved{{border-color:#c6dbb8;background:#f7fbf1}}
.approval-top,.approval-foot{{display:flex;justify-content:space-between;gap:10px;align-items:center}}
.approval-top b{{display:block;font-size:15px}}
.approval-top span:not(.badge){{display:block;margin-top:3px;color:var(--muted);font-size:12px}}
.approval-focus{{margin:10px 0;color:#3f372e;font-weight:800;line-height:1.55}}
.approval-meta{{color:var(--muted);font-size:12px;margin-bottom:10px;line-height:1.6}}
.approval-cols{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}}
.approval-cols h4{{margin:0 0 6px;font-size:12px;color:var(--brand-dark)}}
.approval-cols ul{{margin:0;padding-left:16px;color:#5d554c;font-size:12px;line-height:1.55}}
.approval-foot{{margin-top:10px;padding-top:10px;border-top:1px solid var(--line);font-size:12px;color:var(--muted)}}
.approval-check{{display:inline-flex;align-items:center;gap:6px;font-weight:900;color:var(--brand-dark);white-space:nowrap}}
.confirm-bar{{display:flex;justify-content:flex-end;gap:10px;margin-top:12px;flex-wrap:wrap}}
.muted{{color:#8a8174}}
.links{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:14px}}
a{{color:var(--teal);text-decoration:none;font-weight:800;font-size:13px}}
.links a{{border:1px solid var(--line);background:#fffdf8;border-radius:6px;padding:10px 12px}}
.table-wrap{{overflow:auto;border-radius:7px;border:1px solid var(--line-strong);background:#fffdf8}}
table{{width:100%;border-collapse:collapse;font-size:12px;background:#fffdf8}}
th,td{{border-bottom:1px solid #eadfcd;padding:11px 12px;text-align:left;white-space:nowrap}}
th{{background:#efe4d1;color:#4d4438;position:sticky;top:0;font-size:12px}}
tbody tr:nth-child(even){{background:#fbf5eb}}
tbody tr:hover{{background:#f4ead9}}
.badge{{display:inline-block;padding:3px 9px;border-radius:4px;font-size:11px;font-weight:900;border:1px solid transparent}}
.badge-pass{{background:#e8f2df;color:var(--ok);border-color:#c6dbb8}}
.badge-exception{{background:#f7dfd9;color:var(--danger);border-color:#e7bdb4}}
.badge-pri-high{{background:#f7dfd9;color:var(--danger);border-color:#e7bdb4}}
.badge-pri-mid{{background:#f7ecd0;color:var(--warn);border-color:#e4cb8b}}
.badge-pri-low{{background:#e8f2df;color:var(--ok);border-color:#c6dbb8}}
.inline-meta{{margin:0 0 10px;color:var(--muted);font-size:13px}}
.empty,.empty-text{{color:#8a8174}}
code{{font-family:Consolas,"Courier New",monospace;background:#efe4d1;padding:2px 5px;border-radius:4px;font-size:12px;color:#514532}}
@keyframes floatIn{{from{{opacity:0;transform:translateY(8px)}}to{{opacity:1;transform:translateY(0)}}}}
@keyframes approvalPulse{{0%{{box-shadow:0 0 0 0 rgba(180,81,43,.38);border-color:var(--brand)}}70%{{box-shadow:0 0 0 12px rgba(180,81,43,0);border-color:var(--brand)}}100%{{box-shadow:none}}}}
@media (max-width:920px){{
  body{{padding:14px;background-size:22px 22px,22px 22px,auto,auto,auto}}
  .topbar{{grid-template-columns:1fr}}
  .process{{grid-template-columns:1fr 1fr}}
  .metrics{{grid-template-columns:1fr 1fr}}
  .actions{{grid-template-columns:1fr}}
  .approval-summary{{display:block}}
  .approval-stats{{justify-content:flex-start;margin-top:10px}}
  .approval-grid{{grid-template-columns:1fr}}
  .approval-cols{{grid-template-columns:1fr}}
  .links{{grid-template-columns:1fr}}
  .hero h1{{font-size:24px}}
}}
</style></head><body>
<div class="shell">
<section class="topbar">
  <div class="hero">
    <div class="eyebrow">OPS RECON WORKBENCH</div>
    <h1>电商订单对账工作台</h1>
    <p>面向运营与财务场景的三方对账演示系统：上传订单、支付、物流数据后，规则引擎完成异常识别，Agent 负责生成处理工单与执行轨迹。</p>
  </div>
  <aside class="system-card">
    <div class="status"><i class="dot"></i> 本地服务运行中</div>
    <strong>RPA + Agent<br/>异常处理链路</strong>
    <span>Rule Engine / Function Calling / Agent Trace / Retry Queue</span>
  </aside>
</section>

<section class="process">
  <div class="step"><b>01</b><div><span>数据接入</span><small>订单、支付、物流 CSV 批量上传</small></div></div>
  <div class="step"><b>02</b><div><span>规则对账</span><small>金额、状态、物流链路一致性校验</small></div></div>
  <div class="step"><b>03</b><div><span>Agent 分派</span><small>异常解释、优先级判断、工单生成</small></div></div>
  <div class="step"><b>04</b><div><span>RPA 执行</span><small>Selenium 录入 Mock 工单系统并回写</small></div></div>
</section>

<section class="metrics">
  <div class="metric"><div class="k">订单总数</div><div class="v">{total_orders}</div><small>{report_state}</small></div>
  <div class="metric"><div class="k">自动通过</div><div class="v">{auto_pass}</div><small>无需人工介入</small></div>
  <div class="metric"><div class="k">异常订单</div><div class="v">{exceptions}</div><small>进入工单处理池</small></div>
  <div class="metric"><div class="k">自动化通过率</div><div class="v">{automation_rate_pct:.1f}%</div><small>{ticket_state} / {rpa_state}</small></div>
</section>

<section class="panel">
  <div class="panel-head">
    <h3>业务操作区</h3>
    <span class="panel-kicker">CSV INPUT / TICKET OUTPUT</span>
  </div>
  <div class="actions">
    <form class="action-card" method="post" enctype="multipart/form-data" action="/reconcile" data-submit-label="正在对账...">
      <p class="form-title">步骤 1：上传 <code>orders.csv</code>、<code>payments.csv</code>、<code>logistics.csv</code></p>
      <p class="form-help">系统会解析三份数据，并输出每笔订单的对账结论、异常类型和风险等级。</p>
      <input class="file-input" type="file" name="files" multiple />
      <p style="margin:10px 0 0"><button class="btn" type="submit">开始对账</button></p>
    </form>
    <form class="action-card" method="post" action="/dispatch" data-submit-label="Agent 正在生成...">
      <p class="form-title">步骤 2：基于最近一次对账结果生成异常工单</p>
      <p class="form-help">Agent 会根据异常类型补充处理建议，并记录规划、执行、兜底等关键步骤。</p>
      <span class="action-state">{escape(dispatch_state)}</span>
      <p style="margin:14px 0 0"><button class="btn" type="submit" {dispatch_button_attrs}>{escape(dispatch_button_text)}</button></p>
    </form>
    <form class="action-card" method="post" action="/rpa-submit" data-submit-label="RPA 正在执行...">
      <p class="form-title">步骤 3：Selenium RPA 自动录入 Mock 工单系统</p>
      <p class="form-help">机器人会登录 Mock 系统、填写工单表单、提交并回写外部工单号与截图。</p>
      <span class="action-state {'strong' if rpa_disabled else ''}">{escape(rpa_state_hint)}</span>
      {"<button class='action-shortcut' type='button' data-scroll-target='approval-gate'>去确认 Agent 计划</button>" if rpa_disabled and has_pending_approval else ""}
      <p style="margin:14px 0 0"><button class="btn" type="submit" {rpa_button_attrs}>执行 RPA 录入</button></p>
    </form>
  </div>
  {message_block}
  <div class="links">
    <a href="/last-report" target="_blank">最新对账 JSON</a>
    <a href="/last-tickets" target="_blank">最新工单 JSON</a>
    <a href="/last-rpa" target="_blank">最新 RPA JSON</a>
    <a href="/runtime-config" target="_blank">运行配置 JSON</a>
    <a href="/mock-ticket/login" target="_blank">打开 Mock 工单系统</a>
  </div>
</section>

<section class="panel">
<div class="panel-head"><h3>对账结果</h3><span class="panel-kicker">RECONCILIATION RESULT</span></div>
<div class="table-wrap"><table><thead><tr><th>订单号</th><th>处理结论</th><th>异常类型</th><th>风险等级</th><th>原因说明</th></tr></thead>
<tbody>{rows}</tbody></table></div></section>
<section class="panel">
<div class="panel-head"><h3>异常工单结果</h3><span class="panel-kicker">AGENT TICKET TRACE</span></div>
{approval_panel}
{tickets_html}</section>
<section class="panel">
<div class="panel-head"><h3>RPA 执行结果</h3><span class="panel-kicker">SELENIUM FORM AUTOMATION</span></div>
{rpa_html}</section>
<script>
document.querySelectorAll('form[data-submit-label]').forEach(function(form) {{
  form.addEventListener('submit', function() {{
    var button = form.querySelector('button[type="submit"]:not([disabled])');
    if (!button) return;
    button.textContent = form.getAttribute('data-submit-label') || '正在处理...';
    button.disabled = true;
    form.classList.add('is-submitting');
  }});
}});
document.querySelectorAll('[data-scroll-target]').forEach(function(trigger) {{
  trigger.addEventListener('click', function(event) {{
    event.preventDefault();
    var target = document.getElementById(trigger.getAttribute('data-scroll-target'));
    if (!target) return;
    target.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
    target.classList.remove('focus-pulse');
    void target.offsetWidth;
    target.classList.add('focus-pulse');
  }});
}});
</script>
</div></body></html>"""


def render_mock_ticket_login(error: str = "") -> str:
    error_html = f"<div class='error'>{escape(error)}</div>" if error else ""
    return f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Mock 工单系统 - 登录</title>
{_mock_ticket_style()}
</head><body>
<main class="mock-shell login-shell">
  <section class="login-card">
    <div class="mock-eyebrow">MOCK TICKET CENTER</div>
    <h1>运营异常工单系统</h1>
    <p>用于 Selenium RPA 自动录入演示。默认账号：<code>ops_user</code>，密码：<code>P@ssw0rd</code></p>
    {error_html}
    <form method="post" action="/mock-ticket/login">
      <label for="login-username">用户名</label>
      <input id="login-username" name="username" value="ops_user" autocomplete="username" />
      <label for="login-password">密码</label>
      <input id="login-password" name="password" type="password" value="P@ssw0rd" autocomplete="current-password" />
      <button id="btn-login" class="primary" type="submit">登录系统</button>
    </form>
  </section>
</main>
</body></html>"""


def render_mock_ticket_new() -> str:
    return f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Mock 工单系统 - 新建工单</title>
{_mock_ticket_style()}
</head><body>
<div class="mock-app">
  <aside>
    <h1>TicketOps</h1>
    <a class="active" href="/mock-ticket/new">新建工单</a>
    <a href="/mock-ticket/list">工单列表</a>
    <a href="/">返回对账工作台</a>
  </aside>
  <main>
    <div class="topline">
      <div><span class="mock-eyebrow">FORM AUTOMATION TARGET</span><h2>异常工单录入</h2></div>
      <span class="pill">等待 RPA 填写</span>
    </div>
    <section class="mock-panel">
      <form method="post" action="/mock-ticket/create">
        <div class="grid">
          <div class="field"><label for="ticket-order-id">订单号</label><input id="ticket-order-id" name="order_id" /></div>
          <div class="field"><label for="ticket-exception-type">异常类型</label><input id="ticket-exception-type" name="exception_type" /></div>
          <div class="field"><label for="ticket-priority">优先级</label><input id="ticket-priority" name="priority" /></div>
        </div>
        <div class="field"><label for="ticket-title">工单标题</label><input id="ticket-title" name="title" /></div>
        <div class="field"><label for="ticket-description">处理说明</label><textarea id="ticket-description" name="description"></textarea></div>
        <div class="field"><label for="ticket-agent-source">Agent 来源</label><input id="ticket-agent-source" name="agent_source" /></div>
        <button id="btn-submit-ticket" class="primary" type="submit">提交工单</button>
      </form>
    </section>
  </main>
</div>
</body></html>"""


def render_mock_ticket_success(ticket: dict[str, Any]) -> str:
    return f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Mock 工单系统 - 提交成功</title>
{_mock_ticket_style()}
</head><body>
<div class="mock-app">
  <aside>
    <h1>TicketOps</h1>
    <a href="/mock-ticket/new">新建工单</a>
    <a href="/mock-ticket/list">工单列表</a>
    <a href="/">返回对账工作台</a>
  </aside>
  <main>
    <section class="success-card">
      <span class="pill ok">提交成功</span>
      <h2>工单已进入 Mock 系统</h2>
      <p>外部工单号：<strong id="external-ticket-no">{escape(str(ticket["external_ticket_no"]))}</strong></p>
      <p>订单号：<span id="submitted-order-id">{escape(str(ticket.get("order_id", "-")))}</span></p>
      <a class="button-link" href="/mock-ticket/new">继续新建</a>
      <a class="button-link ghost" href="/mock-ticket/list">查看列表</a>
    </section>
  </main>
</div>
</body></html>"""


def render_mock_ticket_list(tickets: list[dict[str, Any]]) -> str:
    rows = ""
    for ticket in tickets[:200]:
        rows += (
            "<tr>"
            f"<td>{escape(str(ticket.get('external_ticket_no', '-')))}</td>"
            f"<td>{escape(str(ticket.get('order_id', '-')))}</td>"
            f"<td>{escape(_label(EXCEPTION_LABELS, ticket.get('exception_type')))}</td>"
            f"<td>{escape(str(ticket.get('priority', '-')))}</td>"
            f"<td>{escape(str(ticket.get('agent_source', '-')))}</td>"
            f"<td>{escape(str(ticket.get('created_at', '-')))}</td>"
            "</tr>"
        )
    if not rows:
        rows = "<tr><td colspan='6' class='empty'>暂无工单。</td></tr>"
    return f"""<!doctype html><html lang="zh-CN"><head>
<meta charset="UTF-8" /><meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Mock 工单系统 - 工单列表</title>
{_mock_ticket_style()}
</head><body>
<div class="mock-app">
  <aside>
    <h1>TicketOps</h1>
    <a href="/mock-ticket/new">新建工单</a>
    <a class="active" href="/mock-ticket/list">工单列表</a>
    <a href="/">返回对账工作台</a>
  </aside>
  <main>
    <div class="topline">
      <div><span class="mock-eyebrow">SUBMITTED BY RPA</span><h2>工单列表</h2></div>
      <span class="pill">共 {len(tickets)} 条</span>
    </div>
    <section class="mock-panel">
      <table><thead><tr><th>外部工单号</th><th>订单号</th><th>异常类型</th><th>优先级</th><th>Agent 来源</th><th>创建时间</th></tr></thead>
      <tbody>{rows}</tbody></table>
    </section>
  </main>
</div>
</body></html>"""


def _mock_ticket_style() -> str:
    return """<style>
:root{--bg:#ece5d9;--side:#1f2b2d;--panel:#fffaf1;--line:#d6cab7;--ink:#222;--muted:#6f675b;--brand:#b4512b;--ok:#426b3d}
*{box-sizing:border-box}body{margin:0;background:var(--bg);font-family:"Microsoft YaHei","PingFang SC",sans-serif;color:var(--ink)}
code{background:#efe4d1;padding:2px 5px;border-radius:4px}.mock-shell{min-height:100vh;display:grid;place-items:center;padding:24px}
.login-card{width:min(480px,100%);background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:26px;box-shadow:0 18px 40px rgba(47,38,27,.13)}
.login-card h1{margin:10px 0}.login-card p{color:var(--muted);line-height:1.7}.login-card label,.field label{display:block;margin:12px 0 6px;font-size:12px;color:var(--muted);font-weight:800}
input,textarea{width:100%;border:1px solid var(--line);border-radius:6px;background:#fffdf8;padding:10px;font:inherit}textarea{min-height:118px;resize:vertical}
.primary{margin-top:14px;border:0;border-radius:6px;background:var(--brand);color:#fff;height:40px;padding:0 16px;font-weight:800;cursor:pointer}.primary:hover{background:#79371f}
.error{border-left:4px solid #a33a2a;background:#f8dfd8;color:#8d2d20;padding:9px 11px;border-radius:5px;margin:12px 0}
.mock-app{display:grid;grid-template-columns:230px 1fr;min-height:100vh}aside{background:var(--side);color:#fff;padding:22px 16px}aside h1{font-size:19px;margin:0 0 22px}
aside a{display:block;color:#e9e1d3;text-decoration:none;border:1px solid rgba(255,255,255,.12);border-radius:6px;padding:10px 12px;margin-bottom:10px}
aside a.active{background:rgba(180,81,43,.28);border-color:rgba(180,81,43,.72)}main{padding:24px}.topline{display:flex;justify-content:space-between;align-items:center;margin-bottom:14px}.topline h2{margin:6px 0 0}
.mock-eyebrow{font-size:12px;font-weight:900;color:var(--brand);letter-spacing:1.5px}.pill{display:inline-flex;align-items:center;border:1px solid var(--line);background:#fffdf8;border-radius:999px;padding:5px 10px;color:var(--muted);font-size:12px;font-weight:800}.pill.ok{color:var(--ok);border-color:#b9cfad;background:#eef6e8}
.mock-panel,.success-card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:18px;box-shadow:0 12px 28px rgba(47,38,27,.08)}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}table{width:100%;border-collapse:collapse;background:#fffdf8}th,td{border-bottom:1px solid #eadfcd;padding:10px;text-align:left;font-size:13px}th{background:#efe4d1;color:#514532}
.success-card{max-width:680px}.success-card strong{font-size:26px;color:var(--brand)}.button-link{display:inline-flex;margin:10px 8px 0 0;background:var(--brand);color:#fff;text-decoration:none;border-radius:6px;padding:10px 13px;font-weight:800}.button-link.ghost{background:#fffdf8;color:#23636b;border:1px solid var(--line)}
.empty{color:var(--muted)}@media(max-width:860px){.mock-app{grid-template-columns:1fr}.grid{grid-template-columns:1fr}aside{padding:14px}}
</style>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/last-report":
            self._send_json_from_file(LAST_REPORT)
            return
        if parsed.path == "/last-tickets":
            self._send_json_from_file(LAST_TICKETS)
            return
        if parsed.path == "/last-rpa":
            self._send_json_from_file(LAST_RPA)
            return
        if parsed.path == "/mock-ticket" or parsed.path == "/mock-ticket/":
            self._redirect("/mock-ticket/login")
            return
        if parsed.path == "/mock-ticket/login":
            self._send_html(render_mock_ticket_login())
            return
        if parsed.path == "/mock-ticket/new":
            if not self._mock_ticket_logged_in():
                self._redirect("/mock-ticket/login")
                return
            self._send_html(render_mock_ticket_new())
            return
        if parsed.path == "/mock-ticket/list":
            if not self._mock_ticket_logged_in():
                self._redirect("/mock-ticket/login")
                return
            self._send_html(render_mock_ticket_list(_load_json_list(MOCK_TICKET_STORE)))
            return
        if parsed.path == "/rpa-screenshot":
            params = parse_qs(parsed.query)
            self._send_rpa_screenshot(params.get("path", [""])[0])
            return
        if parsed.path == "/alerts":
            params = parse_qs(parsed.query)
            try:
                limit = int(params.get("n", ["50"])[0])
            except ValueError:
                limit = 50
            self._send_json({"alerts": ALERT_LOG.get_recent_alerts(limit)})
            return
        if parsed.path == "/failed-orders":
            self._send_json({"failed_orders": RetryQueue().get_failed_orders()})
            return
        if parsed.path == "/runtime-config":
            self._send_json(
                {
                    "deepseek_enabled": deepseek_enabled(),
                    "deepseek_model": os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
                    "deepseek_base_url": os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
                    "deepseek_cost_mode": os.getenv("DEEPSEEK_COST_MODE", os.getenv("LLM_COST_MODE", "balanced")),
                    "deepseek_critic_mode": os.getenv("DEEPSEEK_CRITIC_MODE", "high_risk"),
                    "deepseek_include_model_summary": os.getenv("DEEPSEEK_INCLUDE_MODEL_SUMMARY", "0"),
                    "server_time": datetime.now().isoformat(timespec="seconds"),
                }
            )
            return
        if parsed.path != "/":
            self.send_error(HTTPStatus.NOT_FOUND, "页面不存在")
            return
        self._send_html(
            render_page(
                report=_load_json(LAST_REPORT),
                ticket_result=_load_json(LAST_TICKETS),
                rpa_result=_load_json(LAST_RPA),
            )
        )

    def do_POST(self) -> None:  # noqa: N802
        if self.path == "/reconcile":
            self._handle_reconcile()
            return
        if self.path == "/dispatch":
            self._handle_dispatch()
            return
        if self.path == "/approve-tickets":
            self._handle_approve_tickets()
            return
        if self.path == "/rpa-submit":
            self._handle_rpa_submit()
            return
        if self.path == "/mock-ticket/login":
            self._handle_mock_ticket_login()
            return
        if self.path == "/mock-ticket/create":
            self._handle_mock_ticket_create()
            return
        self.send_error(HTTPStatus.NOT_FOUND, "页面不存在")

    def _handle_reconcile(self) -> None:
        form = cgi.FieldStorage(
            fp=self.rfile,
            headers=self.headers,
            environ={"REQUEST_METHOD": "POST", "CONTENT_TYPE": self.headers["Content-Type"]},
        )
        entries = form["files"] if "files" in form else []
        if not isinstance(entries, list):
            entries = [entries]

        files: dict[str, bytes] = {}
        for entry in entries:
            if not getattr(entry, "filename", None):
                continue
            files[Path(entry.filename).name.lower()] = entry.file.read()

        ALERT_LOG.log("INFO", "reconcile_start", "Reconcile upload received.", {"file_count": len(files)})
        try:
            orders, pays, logs = parse_triplet(files)
            report = reconcile(orders, pays, logs)
        except Exception as exc:  # noqa: BLE001
            ALERT_LOG.log("ERROR", "reconcile_failed", "Reconcile run failed.", {"error": str(exc)})
            self._send_html(
                render_page(
                    message=f"对账失败：{exc}",
                    report=_load_json(LAST_REPORT),
                    ticket_result=_load_json(LAST_TICKETS),
                )
            )
            return

        out = Path(f"data/processed/recon_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        out.write_text(payload, encoding="utf-8")
        LAST_REPORT.write_text(payload, encoding="utf-8")
        _safe_unlink(LAST_TICKETS)
        _safe_unlink(LAST_RPA)
        ALERT_LOG.log(
            "INFO",
            "reconcile_completed",
            "Reconcile run completed.",
            {
                "total_orders": report.get("total_orders", 0),
                "exception_total": report.get("decision_distribution", {}).get("exception", 0),
                "output": str(out),
            },
        )
        self._send_html(render_page(message=f"对账完成，报告已保存：{out}", report=report, ticket_result=None))

    def _handle_dispatch(self) -> None:
        report = _load_json(LAST_REPORT)
        if not report:
            ALERT_LOG.log("WARN", "dispatch_blocked", "Dispatch requested before reconcile report exists.", {})
            self._send_html(render_page(message="请先完成对账，再生成异常工单。"))
            return
        exception_rows = [row for row in report.get("results", []) if row.get("decision") == "exception"]
        ALERT_LOG.log(
            "INFO",
            "dispatch_start",
            "Ticket dispatch started.",
            {"exception_total": len(exception_rows)},
        )

        retry_queue = RetryQueue(
            max_retries=_env_int("TICKET_DISPATCH_MAX_RETRIES", 0),
            timeout_ms=_env_int("TICKET_DISPATCH_TIMEOUT_MS", 180000),
        )
        for row in exception_rows:
            retry_queue.enqueue(row["order_id"], _dispatch_single_ticket)

        queue_result = retry_queue.process_all(report)
        tickets = queue_result["tickets"]
        failed = queue_result["failed"]
        _apply_ticket_outcomes(report, tickets, failed)

        ticket_result = {
            "ticket_total": queue_result["success_total"],
            "skipped": report.get("decision_distribution", {}).get("auto_pass", 0),
            "failed_total": queue_result["failed_total"],
            "retry_total": queue_result["retry_total"],
            "duration_ms": queue_result["duration_ms"],
            "agent_mode": "llm_function_calling" if deepseek_enabled() else "rule_based",
            "tickets": tickets,
            "failed": failed,
        }

        failed_order_ids = {item["order_id"] for item in failed}
        stats = {
            "processed_total": queue_result["processed_total"],
            "failed_total": queue_result["failed_total"],
            "consecutive_ticket_failures": _longest_failure_streak(report, failed_order_ids),
            "max_processing_ms": queue_result.get("max_processing_ms", 0),
            "duration_ms": queue_result["duration_ms"],
        }
        ALERT_LOG.log(
            "WARN" if failed else "INFO",
            "dispatch_completed",
            "Ticket dispatch completed.",
            {**stats, "ticket_total": ticket_result["ticket_total"]},
        )
        for failure in failed:
            ALERT_LOG.log("ERROR", "ticket_dispatch_failed", "Ticket dispatch failed after retries.", failure)
        ALERT_LOG.check_thresholds(stats)

        out = Path(f"data/processed/recon_tickets_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(ticket_result, ensure_ascii=False, indent=2), encoding="utf-8")
        LAST_TICKETS.write_text(json.dumps(ticket_result, ensure_ascii=False, indent=2), encoding="utf-8")
        LAST_REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        _safe_unlink(LAST_RPA)
        self._send_html(
            render_page(
                message=f"工单生成完成，共生成 {ticket_result['ticket_total']} 条异常工单，请先确认 Agent 处理计划，再执行 RPA。",
                report=report,
                ticket_result=ticket_result,
                rpa_result=None,
            )
        )

    def _handle_approve_tickets(self) -> None:
        ticket_result = _load_json(LAST_TICKETS)
        report = _load_json(LAST_REPORT)
        if not ticket_result or not ticket_result.get("tickets"):
            self._send_html(
                render_page(
                    message="请先生成异常工单，再进行人工确认。",
                    report=report,
                    ticket_result=ticket_result,
                    rpa_result=_load_json(LAST_RPA),
                )
            )
            return

        form = self._read_multi_form()
        action = (form.get("approval_action") or ["selected"])[0]
        if action == "all":
            ticket_nos = {
                str(ticket.get("ticket_no"))
                for ticket in ticket_result.get("tickets", [])
                if ticket.get("approval_status", "pending") == "pending"
            }
        else:
            ticket_nos = {str(value) for value in form.get("ticket_no", []) if str(value).strip()}

        approved_total = _approve_tickets(ticket_result, ticket_nos)
        _sync_report_approval(report, ticket_result)
        _write_json(LAST_TICKETS, ticket_result)
        if report:
            _write_json(LAST_REPORT, report)

        ALERT_LOG.log(
            "INFO",
            "ticket_approval_completed",
            "Human approval gate completed.",
            {"approved_total": approved_total, "selected_total": len(ticket_nos)},
        )
        self._send_html(
            render_page(
                message=f"人工确认完成：本次确认 {approved_total} 条工单。已确认工单可进入 RPA 自动录入。",
                report=report,
                ticket_result=ticket_result,
                rpa_result=_load_json(LAST_RPA),
            )
        )

    def _handle_rpa_submit(self) -> None:
        ticket_result = _load_json(LAST_TICKETS)
        report = _load_json(LAST_REPORT)
        if not ticket_result or not ticket_result.get("tickets"):
            self._send_html(
                render_page(
                    message="请先生成异常工单，再执行 RPA 自动录入。",
                    report=report,
                    ticket_result=ticket_result,
                    rpa_result=_load_json(LAST_RPA),
                )
            )
            return

        approved_tickets = _approved_tickets(ticket_result)
        if not approved_tickets:
            self._send_html(
                render_page(
                    message="没有可执行的已确认工单。请先在“Agent 处理计划确认”区域确认工单，再执行 RPA。",
                    report=report,
                    ticket_result=ticket_result,
                    rpa_result=_load_json(LAST_RPA),
                )
            )
            return

        host = self.headers.get("Host", "127.0.0.1:8030")
        base_url = os.getenv("MOCK_TICKET_BASE_URL", f"http://{host}/mock-ticket")
        rpa_result = submit_tickets_to_mock_system(approved_tickets, base_url=base_url)
        rpa_result["skipped_unapproved_total"] = len(ticket_result.get("tickets", [])) - len(approved_tickets)
        _apply_rpa_outcomes(ticket_result, report, rpa_result)
        _sync_report_approval(report, ticket_result)
        _write_json(LAST_RPA, rpa_result)
        _write_json(LAST_TICKETS, ticket_result)
        if report:
            _write_json(LAST_REPORT, report)

        ALERT_LOG.log(
            "WARN" if rpa_result.get("failed_total") else "INFO",
            "rpa_submit_completed",
            "Selenium RPA ticket submission completed.",
            {
                "success_total": rpa_result.get("success_total", 0),
                "failed_total": rpa_result.get("failed_total", 0),
                "duration_ms": rpa_result.get("duration_ms", 0),
            },
        )
        self._send_html(
            render_page(
                message=(
                    f"RPA 执行完成：成功 {rpa_result.get('success_total', 0)} 条，"
                    f"失败 {rpa_result.get('failed_total', 0)} 条。"
                ),
                report=report,
                ticket_result=ticket_result,
                rpa_result=rpa_result,
            )
        )

    def _handle_mock_ticket_login(self) -> None:
        form = self._read_form()
        username = form.get("username", "")
        password = form.get("password", "")
        expected_user = os.getenv("MOCK_TICKET_USERNAME", "ops_user")
        expected_password = os.getenv("MOCK_TICKET_PASSWORD", "P@ssw0rd")
        if username != expected_user or password != expected_password:
            self._send_html(render_mock_ticket_login("用户名或密码不正确。"))
            return
        self.send_response(HTTPStatus.SEE_OTHER.value)
        self.send_header("Location", "/mock-ticket/new")
        self.send_header("Set-Cookie", "mock_ticket_session=ok; Path=/; SameSite=Lax")
        self.end_headers()

    def _handle_mock_ticket_create(self) -> None:
        if not self._mock_ticket_logged_in():
            self._redirect("/mock-ticket/login")
            return
        ticket = _append_mock_ticket(self._read_form())
        self._send_html(render_mock_ticket_success(ticket))

    def _read_form(self) -> dict[str, str]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length).decode("utf-8")
        parsed = parse_qs(body, keep_blank_values=True)
        return {key: values[0] if values else "" for key, values in parsed.items()}

    def _read_multi_form(self) -> dict[str, list[str]]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        body = self.rfile.read(length).decode("utf-8")
        return parse_qs(body, keep_blank_values=True)

    def _mock_ticket_logged_in(self) -> bool:
        cookie = self.headers.get("Cookie", "")
        return "mock_ticket_session=ok" in cookie

    def _redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.SEE_OTHER.value)
        self.send_header("Location", location)
        self.end_headers()

    def _send_rpa_screenshot(self, raw_path: str) -> None:
        if not raw_path:
            self.send_error(HTTPStatus.NOT_FOUND, "截图不存在")
            return
        requested = Path(unquote(raw_path))
        try:
            resolved = requested.resolve()
            root = RPA_SCREENSHOT_ROOT.resolve()
        except OSError:
            self.send_error(HTTPStatus.NOT_FOUND, "截图不存在")
            return
        if root != resolved and root not in resolved.parents:
            self.send_error(HTTPStatus.FORBIDDEN, "截图路径不允许访问")
            return
        if not resolved.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "截图不存在")
            return
        payload = resolved.read_bytes()
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, data: dict[str, Any]) -> None:
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json_from_file(self, path: Path) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "暂无数据")
            return
        payload = path.read_bytes()
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_html(self, page: str) -> None:
        payload = page.encode("utf-8")
        self.send_response(HTTPStatus.OK.value)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, fmt: str, *args) -> None:  # noqa: ANN001
        return


def run_server(host: str = "127.0.0.1", port: int = 8030) -> None:
    with ThreadingHTTPServer((host, port), Handler) as server:
        print(f"Recon server started at http://{host}:{port}")
        server.serve_forever()


if __name__ == "__main__":
    run_server()
