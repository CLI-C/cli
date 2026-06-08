from __future__ import annotations

import unittest

from services.api.recon_server import (
    _apply_rpa_outcomes,
    _approve_tickets,
    _approved_tickets,
    render_page,
    render_mock_ticket_login,
    render_mock_ticket_new,
)


class ReconRpaIntegrationTests(unittest.TestCase):
    def test_mock_ticket_pages_expose_stable_rpa_selectors(self) -> None:
        login_html = render_mock_ticket_login()
        form_html = render_mock_ticket_new()

        for selector in ("login-username", "login-password", "btn-login"):
            self.assertIn(selector, login_html)
        for selector in (
            "ticket-order-id",
            "ticket-exception-type",
            "ticket-priority",
            "ticket-title",
            "ticket-description",
            "ticket-agent-source",
            "btn-submit-ticket",
        ):
            self.assertIn(selector, form_html)

    def test_apply_rpa_outcomes_writes_back_ticket_and_report(self) -> None:
        ticket_result = {
            "tickets": [
                {
                    "ticket_no": "TK-001",
                    "order_id": "O1001",
                }
            ]
        }
        report = {
            "results": [
                {
                    "order_id": "O1001",
                    "decision": "exception",
                }
            ]
        }
        rpa_result = {
            "results": [
                {
                    "source_ticket_no": "TK-001",
                    "external_ticket_no": "RPA-001",
                    "order_id": "O1001",
                    "status": "success",
                    "elapsed_ms": 123,
                    "error": None,
                    "screenshot_path": "data/processed/rpa_screenshots/O1001.png",
                    "trace": [{"stage": "submit_form", "status": "ok"}],
                }
            ]
        }

        _apply_rpa_outcomes(ticket_result, report, rpa_result)

        ticket = ticket_result["tickets"][0]
        row = report["results"][0]
        self.assertEqual(ticket["external_ticket_no"], "RPA-001")
        self.assertEqual(ticket["rpa_status"], "success")
        self.assertEqual(ticket["rpa_elapsed_ms"], 123)
        self.assertEqual(row["external_ticket_no"], "RPA-001")
        self.assertEqual(row["rpa_status"], "success")

    def test_approval_gate_only_allows_confirmed_tickets_for_rpa(self) -> None:
        ticket_result = {
            "tickets": [
                {"ticket_no": "TK-001", "order_id": "O1001", "approval_status": "pending"},
                {"ticket_no": "TK-002", "order_id": "O1002", "approval_status": "pending"},
            ]
        }

        approved_total = _approve_tickets(ticket_result, {"TK-002"})
        ready = _approved_tickets(ticket_result)

        self.assertEqual(approved_total, 1)
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["ticket_no"], "TK-002")
        self.assertEqual(ready[0]["status"], "approved")

    def test_page_explains_rpa_requires_human_approval(self) -> None:
        report = {
            "total_orders": 1,
            "decision_distribution": {"auto_pass": 0, "exception": 1},
            "automation_rate": 0.0,
            "results": [
                {
                    "order_id": "O1001",
                    "decision": "exception",
                    "exception_type": "amount_mismatch",
                    "risk_level": "high",
                    "reason": "Order amount differs from payment amount.",
                }
            ],
        }
        ticket_result = {
            "ticket_total": 1,
            "agent_mode": "llm_function_calling",
            "tickets": [
                {
                    "ticket_no": "TK-001",
                    "order_id": "O1001",
                    "exception_type": "amount_mismatch",
                    "exception_reason": "Order amount differs from payment amount.",
                    "priority": "P1",
                    "approval_status": "pending",
                    "status": "pending_approval",
                    "agent_source": "deepseek:test",
                    "agent_trace": [],
                    "agent_plan": {"actions": ["check amount"], "sop_reference": ["SOP-1"], "tool_sequence": ["human_approval_gate"]},
                }
            ],
        }

        html = render_page(report=report, ticket_result=ticket_result)

        self.assertIn("当前可执行 0 条", html)
        self.assertIn("去确认 Agent 计划", html)
        self.assertIn("data-scroll-target='approval-gate'", html)
        self.assertIn("执行 RPA 录入</button>", html)
        self.assertIn("disabled", html)

    def test_page_does_not_link_to_missing_approval_gate_when_no_tickets_exist(self) -> None:
        report = {
            "total_orders": 1,
            "decision_distribution": {"auto_pass": 0, "exception": 1},
            "automation_rate": 0.0,
            "results": [
                {
                    "order_id": "O1001",
                    "decision": "exception",
                    "exception_type": "amount_mismatch",
                    "risk_level": "high",
                    "reason": "Order amount differs from payment amount.",
                }
            ],
        }
        ticket_result = {
            "ticket_total": 0,
            "agent_mode": "llm_function_calling",
            "tickets": [],
            "failed": [{"order_id": "O1001", "error": "simulated failure"}],
        }

        html = render_page(report=report, ticket_result=ticket_result)

        self.assertIn("当前没有可确认工单，请先重新生成异常工单", html)
        self.assertNotIn("去确认 Agent 计划", html)
        self.assertNotIn("data-scroll-target='approval-gate'", html)


if __name__ == "__main__":
    unittest.main()
