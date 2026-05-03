from __future__ import annotations

import csv
import json
import unittest
import uuid
from pathlib import Path
import shutil

from services.synthetic.build_inbox_batch import build


class InboxBuilderTests(unittest.TestCase):
    def test_build_inbox_batch_creates_mail_structure(self) -> None:
        root = Path("tests/_tmp") / f"inbox_builder_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        try:
            dataset_dir = root / "batch_test"
            dataset_dir.mkdir(parents=True, exist_ok=True)
            docs_dir = dataset_dir / "invoice_docs"
            docs_dir.mkdir(parents=True, exist_ok=True)

            invoice_doc = docs_dir / "SAMPLE-00001_INV2026000001.txt"
            invoice_doc.write_text("SAMPLE INVOICE", encoding="utf-8")

            self._write_csv(
                dataset_dir / "invoices.csv",
                [
                    {
                        "sample_id": "SAMPLE-00001",
                        "scenario": "normal",
                        "invoice_no": "INV2026000001",
                        "supplier_id": "SUP0001",
                        "supplier_name": "SAMPLE Supplier 001",
                        "supplier_tax_id": "123",
                        "po_no": "PO2026000001",
                        "total_amount": "1000.0",
                        "tax_amount": "130.0",
                        "invoice_date": "2026-01-01",
                        "bank_account": "62123",
                        "ocr_confidence": "0.95",
                        "has_attachment": "True",
                        "currency": "CNY",
                        "document_path": str(invoice_doc.resolve()),
                    }
                ],
            )
            self._write_csv(
                dataset_dir / "emails.csv",
                [
                    {
                        "sample_id": "SAMPLE-00001",
                        "mail_subject": "Invoice INV2026000001",
                        "sender": "ap@test",
                        "received_at": "2026-01-01 09:00:00",
                        "attachment_name": invoice_doc.name,
                    }
                ],
            )
            self._write_csv(
                dataset_dir / "ground_truth.csv",
                [
                    {
                        "sample_id": "SAMPLE-00001",
                        "scenario": "normal",
                        "expected_decision": "auto_post",
                        "expected_risk_level": "low",
                        "expected_exception_type": "",
                        "expected_next_action": "post_to_erp",
                        "expected_reason": "All checks passed",
                        "rule_hits": "['auto_post_ready']",
                    }
                ],
            )

            out_dir = build(dataset_dir=dataset_dir, output_root=root / "inbox")
            mail_dir = out_dir / "mail_00001_SAMPLE-00001"

            self.assertTrue((mail_dir / "metadata.json").exists())
            self.assertTrue((mail_dir / "body.txt").exists())
            self.assertTrue((mail_dir / "attachments" / invoice_doc.name).exists())
            self.assertTrue((out_dir / "mail_index.csv").exists())
            self.assertTrue((out_dir / "summary.json").exists())

            metadata = json.loads((mail_dir / "metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["expected_decision"], "auto_post")
            self.assertIn(invoice_doc.name, metadata["attachments"])
        finally:
            if root.exists():
                shutil.rmtree(root)

    @staticmethod
    def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    unittest.main()
