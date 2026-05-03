from __future__ import annotations

import unittest
from pathlib import Path

from services.pipeline.upload_analyzer import (
    analyze_invoice_payloads,
    parse_invoice_text,
    parse_uploaded_file,
)


class UploadAnalyzerTests(unittest.TestCase):
    def test_parse_invoice_text(self) -> None:
        text = "\n".join(
            [
                "InvoiceNo: INV-DEMO-001",
                "Supplier: SAMPLE Supplier 001",
                "SupplierTaxID: 123456789012345",
                "PO: PO2026000001",
                "AmountTotal: 1000.00",
                "TaxAmount: 130.00",
                "InvoiceDate: 2026-02-01",
                "BankAccount: 621234567890123456",
                "OCRConfidence(simulated): 0.95",
            ]
        )
        parsed = parse_invoice_text(text, "demo.txt")
        self.assertEqual(parsed["invoice_no"], "INV-DEMO-001")
        self.assertEqual(parsed["po_no"], "PO2026000001")
        self.assertEqual(parsed["total_amount"], 1000.0)

    def test_parse_uploaded_csv(self) -> None:
        csv_content = (
            "invoice_no,supplier_id,supplier_name,supplier_tax_id,po_no,total_amount,"
            "tax_amount,invoice_date,bank_account,ocr_confidence,has_attachment,currency\n"
            "INV-1,SUP0001,SAMPLE Supplier 001,123456789012345,PO2026000001,1000,130,"
            "2026-02-01,621234567890123456,0.95,true,CNY\n"
        )
        rows = parse_uploaded_file("demo.csv", csv_content.encode("utf-8"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["invoice_no"], "INV-1")

    def test_analyze_payloads(self) -> None:
        payloads = [
            {
                "invoice_no": "INV-X-001",
                "supplier_id": None,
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
            }
        ]
        dataset = Path("data/synthetic/batch_20260429_133631")
        report = analyze_invoice_payloads(payloads, dataset_dir=dataset)
        self.assertIn("decision_distribution", report)
        self.assertEqual(report["total_invoices"], 1)


if __name__ == "__main__":
    unittest.main()

