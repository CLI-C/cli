from __future__ import annotations

import unittest

from services.recon.agent import enrich_exception


class ReconAgentTests(unittest.TestCase):
    def test_enrich_amount_mismatch(self) -> None:
        advice = enrich_exception(
            order_id="O1002",
            exception_type="amount_mismatch",
            risk_level="high",
            reason="Order amount differs from payment amount.",
            next_action="create_ticket",
        )
        self.assertEqual(advice.priority, "P1")
        self.assertIn("amount_mismatch", advice.ticket_title)
        self.assertGreaterEqual(len(advice.review_checklist), 3)


if __name__ == "__main__":
    unittest.main()

