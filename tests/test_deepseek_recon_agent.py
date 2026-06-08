from __future__ import annotations

import unittest
from dataclasses import dataclass
from typing import Any
from unittest.mock import patch

from services.recon.agent import DeepSeekReconAdvisor, enrich_exception


@dataclass(frozen=True)
class _FakeConfig:
    model: str = "fake-model"


class _FakeToolClient:
    config = _FakeConfig()

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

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
        self.messages = messages
        self.tools = tools
        self.tool_name = tool_name
        self.calls.append(
            {
                "tool_name": tool_name,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "include_summary": include_summary,
                "summary_max_tokens": summary_max_tokens,
            }
        )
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
            ), None if not include_summary else "Plan completed."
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
        ), None if not include_summary else "Tool call completed."


class DeepSeekReconAdvisorTests(unittest.TestCase):
    @patch.dict(
        "os.environ",
        {
            "DEEPSEEK_COST_MODE": "low",
            "DEEPSEEK_INCLUDE_MODEL_SUMMARY": "0",
            "DEEPSEEK_CRITIC_MODE": "off",
        },
        clear=False,
    )
    def test_uses_tool_calling_client_when_enabled(self) -> None:
        client = _FakeToolClient()
        advisor = DeepSeekReconAdvisor(client=client)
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
        self.assertIsNone(advice.model_summary)
        self.assertIsNotNone(advice.trace)
        self.assertGreaterEqual(len(advice.trace or []), 2)
        self.assertEqual((advice.trace or [])[0].stage, "planner")
        self.assertEqual(
            ["plan_recon_handling", "draft_recon_ticket"],
            [call["tool_name"] for call in client.calls[:2]],
        )
        self.assertFalse(client.calls[0]["include_summary"])
        self.assertFalse(client.calls[1]["include_summary"])

    @patch.dict(
        "os.environ",
        {
            "DEEPSEEK_COST_MODE": "standard",
            "DEEPSEEK_INCLUDE_MODEL_SUMMARY": "1",
            "DEEPSEEK_CRITIC_MODE": "off",
        },
        clear=False,
    )
    def test_can_include_model_summary_when_configured(self) -> None:
        client = _FakeToolClient()
        advisor = DeepSeekReconAdvisor(client=client)
        advice = enrich_exception(
            order_id="O1002",
            exception_type="amount_mismatch",
            risk_level="high",
            reason="Order amount differs from payment amount.",
            next_action="create_ticket",
            use_llm=True,
            advisor=advisor,
        )
        self.assertEqual(advice.model_summary, "Tool call completed.")
        self.assertFalse(client.calls[0]["include_summary"])
        self.assertTrue(client.calls[1]["include_summary"])

    @patch.dict(
        "os.environ",
        {
            "DEEPSEEK_COST_MODE": "balanced",
            "DEEPSEEK_INCLUDE_MODEL_SUMMARY": "0",
            "DEEPSEEK_ENABLE_CRITIC": "auto",
            "DEEPSEEK_CRITIC_MODE": "high_risk",
        },
        clear=False,
    )
    def test_balanced_mode_runs_llm_critic_for_high_risk(self) -> None:
        client = _FakeToolClient()
        advisor = DeepSeekReconAdvisor(client=client)
        advice = enrich_exception(
            order_id="O1002",
            exception_type="amount_mismatch",
            risk_level="high",
            reason="Order amount differs from payment amount.",
            next_action="create_ticket",
            use_llm=True,
            advisor=advisor,
        )
        self.assertEqual(
            ["plan_recon_handling", "draft_recon_ticket", "review_recon_ticket"],
            [call["tool_name"] for call in client.calls],
        )
        self.assertEqual((advice.trace or [])[-1].stage, "critic")
        self.assertIn("deepseek", (advice.trace or [])[-1].source)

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
