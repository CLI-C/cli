from __future__ import annotations

import csv
import json
import shutil
import unittest
import uuid
from pathlib import Path

from services.pipeline.smoke_run import run_smoke


class SmokeRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path("tests/_tmp") / f"smoke_{uuid.uuid4().hex}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.dataset_dir = self.root / "batch_test"
        self.inbox_dir = self.root / "inbox_test"
        self.dataset_dir.mkdir(parents=True, exist_ok=True)
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self._write_dataset()
        self._write_inbox()

    def tearDown(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)

    def test_smoke_run_respects_top_n(self) -> None:
        summary = run_smoke(self.inbox_dir, self.dataset_dir, top_n=1)
        self.assertEqual(summary["total_cases"], 1)

    def _write_dataset(self) -> None:
        docs = self.dataset_dir / "invoice_docs"
        docs.mkdir(parents=True, exist_ok=True)
        for i in [1, 2]:
            (docs / f"SAMPLE-0000{i}_INV{i}.txt").write_text("SAMPLE", encoding="utf-8")

        self._write_csv(
            self.dataset_dir / "suppliers.csv",
            [
                {
                    "supplier_id": "SUP0001",
                    "supplier_name": "SAMPLE Supplier 001",
                    "supplier_tax_id": "123456789012345",
                    "bank_account": "621234567890123456",
                }
            ],
        )
        self._write_csv(
            self.dataset_dir / "purchase_orders.csv",
            [
                {
                    "po_no": "PO2026000001",
                    "supplier_id": "SUP0001",
                    "total_amount": "1000.0",
                    "currency": "CNY",
                    "status": "open",
                }
            ],
        )
        self._write_csv(
            self.dataset_dir / "invoices.csv",
            [
                {
                    "sample_id": "SAMPLE-00001",
                    "scenario": "normal",
                    "invoice_no": "INV1",
                    "supplier_id": "SUP0001",
                    "supplier_name": "SAMPLE Supplier 001",
                    "supplier_tax_id": "123456789012345",
                    "po_no": "PO2026000001",
                    "total_amount": "1000.0",
                    "tax_amount": "130.0",
                    "invoice_date": "2026-01-01",
                    "bank_account": "621234567890123456",
                    "ocr_confidence": "0.95",
                    "has_attachment": "True",
                    "currency": "CNY",
                    "document_path": str((docs / "SAMPLE-00001_INV1.txt").resolve()),
                },
                {
                    "sample_id": "SAMPLE-00002",
                    "scenario": "missing_po",
                    "invoice_no": "INV2",
                    "supplier_id": "SUP0001",
                    "supplier_name": "SAMPLE Supplier 001",
                    "supplier_tax_id": "123456789012345",
                    "po_no": "",
                    "total_amount": "1000.0",
                    "tax_amount": "130.0",
                    "invoice_date": "2026-01-02",
                    "bank_account": "621234567890123456",
                    "ocr_confidence": "0.95",
                    "has_attachment": "True",
                    "currency": "CNY",
                    "document_path": str((docs / "SAMPLE-00002_INV2.txt").resolve()),
                },
            ],
        )

    def _write_inbox(self) -> None:
        for idx, sample_id in enumerate(["SAMPLE-00001", "SAMPLE-00002"], start=1):
            mail = self.inbox_dir / f"mail_{idx:05d}_{sample_id}"
            (mail / "attachments").mkdir(parents=True, exist_ok=True)
            (mail / "body.txt").write_text("SAMPLE EMAIL", encoding="utf-8")
            (mail / "metadata.json").write_text(
                json.dumps(
                    {
                        "sample_id": sample_id,
                        "mail_subject": "x",
                        "sender": "x",
                        "received_at": "x",
                        "attachments": [],
                    },
                    ensure_ascii=True,
                    indent=2,
                ),
                encoding="utf-8",
            )

    @staticmethod
    def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    unittest.main()

