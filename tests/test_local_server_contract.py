from __future__ import annotations

import unittest

from services.api.local_server import evaluate_payload, evaluate_with_agent_payload


class LocalServerContractTests(unittest.TestCase):
    def build_payload(self) -> dict:
        return {
            "invoice": {
                "invoice_no": "INV2026000001",
                "supplier_id": "SUP0001",
                "supplier_name": "SAMPLE Supplier 001",
                "supplier_tax_id": "123456789012345",
                "po_no": "PO2026000001",
                "total_amount": 1000.0,
                "tax_amount": 130.0,
                "invoice_date": "2026-02-01",
                "bank_account": "621234567890123456",
                "ocr_confidence": 0.95,
                "has_attachment": True,
                "currency": "CNY",
            },
            "suppliers": [
                {
                    "supplier_id": "SUP0001",
                    "supplier_name": "SAMPLE Supplier 001",
                    "supplier_tax_id": "123456789012345",
                    "bank_account": "621234567890123456",
                }
            ],
            "purchase_orders": [
                {
                    "po_no": "PO2026000001",
                    "supplier_id": "SUP0001",
                    "total_amount": 1000.0,
                    "currency": "CNY",
                    "status": "open",
                }
            ],
            "historical_invoice_keys": [],
        }

    def test_evaluate_payload_returns_expected_contract(self) -> None:
        payload = self.build_payload()
        result = evaluate_payload(payload)
        self.assertEqual(result["decision"], "auto_post")
        self.assertEqual(result["next_action"], "post_to_erp")
        self.assertIn("rule_hits", result)

    def test_evaluate_with_agent_returns_enriched_fields(self) -> None:
        payload = self.build_payload()
        result = evaluate_with_agent_payload(payload)
        self.assertIn("agent_summary", result)
        self.assertIn("review_checklist", result)
        self.assertEqual(result["decision"], "auto_post")

    def test_evaluate_with_agent_can_disable_checklist(self) -> None:
        payload = self.build_payload()
        payload["agent_options"] = {"include_checklist": False}
        result = evaluate_with_agent_payload(payload)
        self.assertEqual(result["review_checklist"], [])


if __name__ == "__main__":
    unittest.main()
