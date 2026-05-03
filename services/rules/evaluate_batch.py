from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from services.rules.engine import RuleEngine
from services.rules.models import InvoiceInput, PurchaseOrder, SupplierMaster


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def to_float(value: str) -> float:
    return float(value) if value is not None and value != "" else 0.0


def to_bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def run(dataset_dir: Path) -> dict[str, object]:
    suppliers_raw = load_csv(dataset_dir / "suppliers.csv")
    po_raw = load_csv(dataset_dir / "purchase_orders.csv")
    invoices_raw = load_csv(dataset_dir / "invoices.csv")
    truth_raw = load_csv(dataset_dir / "ground_truth.csv")

    supplier_index = {
        row["supplier_id"]: SupplierMaster(
            supplier_id=row["supplier_id"],
            supplier_name=row["supplier_name"],
            supplier_tax_id=row["supplier_tax_id"],
            bank_account=row["bank_account"],
        )
        for row in suppliers_raw
    }
    supplier_tax_index = {row.supplier_tax_id: row for row in supplier_index.values()}
    po_index = {
        row["po_no"]: PurchaseOrder(
            po_no=row["po_no"],
            supplier_id=row["supplier_id"],
            total_amount=to_float(row["total_amount"]),
            currency=row.get("currency", "CNY"),
            status=row.get("status", "open"),
        )
        for row in po_raw
    }
    truth_index = {row["sample_id"]: row for row in truth_raw}

    engine = RuleEngine()
    historical: set[tuple[str, str]] = set()
    decision_hits = 0
    exception_hits = 0
    total = len(invoices_raw)
    mismatches: list[dict[str, str]] = []

    for row in invoices_raw:
        invoice = InvoiceInput(
            invoice_no=row["invoice_no"],
            supplier_id=row.get("supplier_id") or None,
            supplier_name=row["supplier_name"],
            supplier_tax_id=row["supplier_tax_id"],
            po_no=row.get("po_no") or None,
            total_amount=to_float(row["total_amount"]),
            tax_amount=to_float(row["tax_amount"]),
            invoice_date=row["invoice_date"],
            bank_account=row["bank_account"],
            ocr_confidence=to_float(row["ocr_confidence"]),
            has_attachment=to_bool(row["has_attachment"]),
            currency=row.get("currency", "CNY"),
        )

        result = engine.evaluate(
            invoice=invoice,
            suppliers_by_id=supplier_index,
            suppliers_by_tax_id=supplier_tax_index,
            po_index=po_index,
            historical_keys=historical,
        )
        key = (invoice.invoice_no, invoice.supplier_tax_id)
        if key not in historical:
            historical.add(key)

        expected = truth_index[row["sample_id"]]
        if result.decision == expected["expected_decision"]:
            decision_hits += 1
        if (result.exception_type or "") == (expected["expected_exception_type"] or ""):
            exception_hits += 1
        if result.decision != expected["expected_decision"] or (
            (result.exception_type or "") != (expected["expected_exception_type"] or "")
        ):
            mismatches.append(
                {
                    "sample_id": row["sample_id"],
                    "expected_decision": expected["expected_decision"],
                    "actual_decision": result.decision,
                    "expected_exception_type": expected["expected_exception_type"],
                    "actual_exception_type": result.exception_type or "",
                }
            )

    summary = {
        "dataset_dir": str(dataset_dir.resolve()),
        "total_samples": total,
        "decision_accuracy": round(decision_hits / total, 4) if total else 0.0,
        "exception_accuracy": round(exception_hits / total, 4) if total else 0.0,
        "mismatch_count": len(mismatches),
        "mismatches_preview": mismatches[:10],
    }
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Replay synthetic batch and score rule outputs.")
    parser.add_argument("--dataset-dir", required=True, help="Path to synthetic batch directory.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    result = run(Path(args.dataset_dir))
    print(json.dumps(result, ensure_ascii=True, indent=2))

