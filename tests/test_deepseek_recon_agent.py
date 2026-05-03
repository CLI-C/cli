from __future__ import annotations

import unittest
from dataclasses import dataclass
from typing import Any

from services.recon.agent import DeepSeekReconAdvisor, enrich_exception


@dataclass(frozen=True)
class _FakeConfig:
    model: str = "fake-model"


class _FakeToolClient:
    config = _FakeConfig()

    def run_tool_call(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        tool_name: str,
        execute_tool: Any,
    ) -> tuple[dict[str, Any], str]:
        self.messages = messages
        self.tools = tools
        self.tool_name = tool_name
        if tool_name == "plan_recon_handling":
            return execute_tool(
                {
                    "focus": "check mismatch root cause",
                    "actions": [
                        "inspect payment flow",
                        "verify promotion adjustments",
                        "confirm logistics sync",
                    ],
                    "escalate_if": "risk is high",
                }
            ), "Plan completed."
        return execute_tool(
            {
                "priority": "P1",
                "ticket_title": "[P1] LLM drafted ticket - O1002",
                "ticket_description": "LLM structured description.",
                "customer_message_draft": "We are checking the reconciliation exception.",
                "review_checklist": [
                    "Check payment gateway record.",
                    "Check order amount.",
                    "Check promotion adjustment.",
                ],
            }
        ), "Tool call completed."


class DeepSeekReconAdvisorTests(unittest.TestCase):
    def test_uses_tool_calling_client_when_enabled(self) -> None:
        advisor = DeepSeekReconAdvisor(client=_FakeToolClient())
        advice = enrich_exception(
            order_id="O1002",
            exception_type="amount_mismatch",
            risk_level="high",
            reason="Order amount differs from payment amount.",
            next_action="create_ticket",
            use_llm=True,
            advisor=advisor,
        )
        self.assertEqual(advice.priority, "P1")
        self.assertEqual(advice.source, "deepseek:fake-model")
        self.assertIn("LLM drafted", advice.ticket_title)
        self.assertEqual(advice.model_summary, "Tool call completed.")
        self.assertIsNotNone(advice.trace)
        self.assertGreaterEqual(len(advice.trace or []), 2)
        self.assertEqual((advice.trace or [])[0].stage, "planner")

    def test_falls_back_to_rule_based_when_llm_fails(self) -> None:
        class BrokenAdvisor:
            def enrich_exception(self, **kwargs):  # noqa: ANN001, ANN003
                raise ValueError("simulated llm failure")

        advice = enrich_exception(
            order_id="O1002",
            exception_type="amount_mismatch",
            risk_level="high",
            reason="Order amount differs from payment amount.",
            next_action="create_ticket",
            use_llm=True,
            advisor=BrokenAdvisor(),  # type: ignore[arg-type]
        )
        self.assertEqual(advice.source, "rule_fallback")
        self.assertIn("simulated llm failure", advice.fallback_reason or "")
        self.assertIn("amount_mismatch", advice.ticket_title)
        self.assertIsNotNone(advice.trace)


if __name__ == "__main__":
    unittest.main()
