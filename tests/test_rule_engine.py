from __future__ import annotations

import unittest

from services.rules import InvoiceInput, PurchaseOrder, RuleConfig, RuleEngine, SupplierMaster


def build_fixture() -> tuple[SupplierMaster, PurchaseOrder]:
    supplier = SupplierMaster(
        supplier_id="SUP0001",
        supplier_name="SAMPLE Supplier 001",
        supplier_tax_id="123456789012345",
        bank_account="621234567890123456",
    )
    po = PurchaseOrder(
        po_no="PO2026000001",
        supplier_id="SUP0001",
        total_amount=1000.0,
        currency="CNY",
        status="open",
    )
    return supplier, po


def build_invoice(**overrides: object) -> InvoiceInput:
    base = dict(
        invoice_no="INV2026000001",
        supplier_id="SUP0001",
        supplier_name="SAMPLE Supplier 001",
        supplier_tax_id="123456789012345",
        po_no="PO2026000001",
        total_amount=1000.0,
        tax_amount=130.0,
        invoice_date="2026-02-01",
        bank_account="621234567890123456",
        ocr_confidence=0.95,
        has_attachment=True,
        currency="CNY",
    )
    base.update(overrides)
    return InvoiceInput(**base)


class RuleEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = RuleEngine(RuleConfig(ocr_confidence_threshold=0.82, amount_tolerance_ratio=0.02))
        self.supplier, self.po = build_fixture()
        self.suppliers_by_id = {self.supplier.supplier_id: self.supplier}
        self.suppliers_by_tax = {self.supplier.supplier_tax_id: self.supplier}
        self.po_index = {self.po.po_no: self.po}

    def evaluate(self, invoice: InvoiceInput, historical: set[tuple[str, str]] | None = None):
        return self.engine.evaluate(
            invoice=invoice,
            suppliers_by_id=self.suppliers_by_id,
            suppliers_by_tax_id=self.suppliers_by_tax,
            po_index=self.po_index,
            historical_keys=historical or set(),
        )

    def test_auto_post_when_all_rules_pass(self) -> None:
        result = self.evaluate(build_invoice())
        self.assertEqual(result.decision, "auto_post")
        self.assertEqual(result.next_action, "post_to_erp")

    def test_duplicate_invoice_is_rejected(self) -> None:
        invoice = build_invoice()
        result = self.evaluate(invoice, historical={(invoice.invoice_no, invoice.supplier_tax_id)})
        self.assertEqual(result.decision, "reject")
        self.assertEqual(result.exception_type, "duplicate_invoice")

    def test_low_confidence_routes_to_manual_review(self) -> None:
        result = self.evaluate(build_invoice(ocr_confidence=0.75))
        self.assertEqual(result.decision, "manual_review")
        self.assertEqual(result.exception_type, "low_confidence")

    def test_bank_change_routes_to_high_risk_manual_review(self) -> None:
        result = self.evaluate(build_invoice(bank_account="621234567890123499"))
        self.assertEqual(result.decision, "manual_review")
        self.assertEqual(result.risk_level, "high")
        self.assertEqual(result.exception_type, "bank_changed")

    def test_amount_mismatch_routes_to_manual_review(self) -> None:
        result = self.evaluate(build_invoice(total_amount=1200.0, tax_amount=156.0))
        self.assertEqual(result.decision, "manual_review")
        self.assertEqual(result.exception_type, "amount_mismatch")


if __name__ == "__main__":
    unittest.main()

