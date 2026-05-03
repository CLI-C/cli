from __future__ import annotations

import csv
import json
import shutil
import unittest
import uuid
from pathlib import Path

from services.pipeline.process_inbox_batch import process_batch
from services.runtime import RunStore


class ProcessInboxBatchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path("tests/_tmp") / f"pipeline_{uuid.uuid4().hex}"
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

    def test_process_batch_writes_outputs_and_logs(self) -> None:
        db_path = self.root / "run_logs.db"
        processed_root = self.root / "processed"
        exception_root = self.root / "exception"

        summary = process_batch(
            inbox_dir=self.inbox_dir,
            dataset_dir=self.dataset_dir,
            run_id="run_test",
            db_path=db_path,
            processed_root=processed_root,
            exception_root=exception_root,
        )

        self.assertEqual(summary["total_cases"], 2)
        self.assertEqual(summary["auto_post_cases"], 1)
        self.assertEqual(summary["manual_review_cases"], 1)

        self.assertTrue((processed_root / "run_test" / "SAMPLE-00001.json").exists())
        self.assertTrue((exception_root / "run_test" / "SAMPLE-00002.json").exists())
        self.assertTrue((processed_root / "run_test" / "run_summary.json").exists())

        store = RunStore(db_path)
        metrics = store.get_global_metrics()
        self.assertEqual(metrics["total_cases"], 2)
        self.assertEqual(metrics["manual_review_cases"], 1)
        self.assertEqual(len(store.list_exceptions()), 1)

    def _write_dataset(self) -> None:
        invoice_docs = self.dataset_dir / "invoice_docs"
        invoice_docs.mkdir(parents=True, exist_ok=True)
        (invoice_docs / "SAMPLE-00001_INV2026000001.txt").write_text("SAMPLE", encoding="utf-8")
        (invoice_docs / "SAMPLE-00002_INV2026000002.txt").write_text("SAMPLE", encoding="utf-8")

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
                    "invoice_no": "INV2026000001",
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
                    "document_path": str(
                        (self.dataset_dir / "invoice_docs" / "SAMPLE-00001_INV2026000001.txt").resolve()
                    ),
                },
                {
                    "sample_id": "SAMPLE-00002",
                    "scenario": "missing_po",
                    "invoice_no": "INV2026000002",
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
                    "document_path": str(
                        (self.dataset_dir / "invoice_docs" / "SAMPLE-00002_INV2026000002.txt").resolve()
                    ),
                },
            ],
        )

    def _write_inbox(self) -> None:
        for idx, sample_id in enumerate(["SAMPLE-00001", "SAMPLE-00002"], start=1):
            mail_dir = self.inbox_dir / f"mail_{idx:05d}_{sample_id}"
            attachments = mail_dir / "attachments"
            attachments.mkdir(parents=True, exist_ok=True)
            (mail_dir / "body.txt").write_text("SAMPLE EMAIL", encoding="utf-8")
            metadata = {
                "sample_id": sample_id,
                "mail_subject": f"Invoice for {sample_id}",
                "sender": "ap@test",
                "received_at": "2026-01-01 09:00:00",
                "attachments": [],
            }
            (mail_dir / "metadata.json").write_text(
                json.dumps(metadata, ensure_ascii=True, indent=2),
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

