from __future__ import annotations

import unittest
from pathlib import Path


class MockErpContractTests(unittest.TestCase):
    def test_required_selectors_exist(self) -> None:
        html = Path("mock_erp/index.html").read_text(encoding="utf-8")
        required_ids = [
            "login-username",
            "login-password",
            "login-company-code",
            "login-button",
            "field-invoice-no",
            "field-supplier-id",
            "field-supplier-name",
            "field-po-no",
            "field-amount-total",
            "field-tax-amount",
            "field-invoice-date",
            "field-bank-account",
            "field-currency",
            "btn-submit-posting",
            "posting-document-number",
            "posted-table-body",
        ]
        for selector_id in required_ids:
            self.assertIn(f'id="{selector_id}"', html)


if __name__ == "__main__":
    unittest.main()

