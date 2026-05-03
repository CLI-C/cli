from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from services.api.local_server import evaluate_with_agent_payload
from services.runtime import RunStore
from services.runtime.store import CaseLog


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def to_float(value: str) -> float:
    return float(value) if value is not None and value != "" else 0.0


def to_bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def build_invoice_payload(invoice_row: dict[str, str]) -> dict[str, object]:
    return {
        "invoice_no": invoice_row["invoice_no"],
        "supplier_id": invoice_row.get("supplier_id") or None,
        "supplier_name": invoice_row["supplier_name"],
        "supplier_tax_id": invoice_row["supplier_tax_id"],
        "po_no": invoice_row.get("po_no") or None,
        "total_amount": to_float(invoice_row["total_amount"]),
        "tax_amount": to_float(invoice_row["tax_amount"]),
        "invoice_date": invoice_row["invoice_date"],
        "bank_account": invoice_row["bank_account"],
        "ocr_confidence": to_float(invoice_row["ocr_confidence"]),
        "has_attachment": to_bool(invoice_row["has_attachment"]),
        "currency": invoice_row.get("currency", "CNY"),
    }


def process_batch(
    inbox_dir: Path,
    dataset_dir: Path,
    run_id: str | None = None,
    db_path: Path = Path("data/processed/run_logs.db"),
    processed_root: Path = Path("data/processed"),
    exception_root: Path = Path("data/exception"),
) -> dict[str, object]:
    run_name = run_id or datetime.now().strftime("run_%Y%m%d_%H%M%S")
    store = RunStore(db_path)
    store.ensure_run(run_name, source_batch=dataset_dir.name)

    invoice_rows = {row["sample_id"]: row for row in read_csv(dataset_dir / "invoices.csv")}
    suppliers = read_csv(dataset_dir / "suppliers.csv")
    purchase_orders = read_csv(dataset_dir / "purchase_orders.csv")
    historical_keys: list[tuple[str, str]] = []

    processed_dir = processed_root / run_name
    exception_dir = exception_root / run_name
    processed_dir.mkdir(parents=True, exist_ok=True)
    exception_dir.mkdir(parents=True, exist_ok=True)

    decision_counter: Counter[str] = Counter()
    duration_list: list[int] = []
    total = 0

    mail_dirs = sorted([p for p in inbox_dir.iterdir() if p.is_dir() and p.name.startswith("mail_")])
    for mail_dir in mail_dirs:
        metadata_path = mail_dir / "metadata.json"
        if not metadata_path.exists():
            continue

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        sample_id = metadata["sample_id"]
        if sample_id not in invoice_rows:
            continue
        invoice_row = invoice_rows[sample_id]

        payload = {
            "invoice": build_invoice_payload(invoice_row),
            "suppliers": suppliers,
            "purchase_orders": [
                {
                    "po_no": row["po_no"],
                    "supplier_id": row["supplier_id"],
                    "total_amount": to_float(row["total_amount"]),
                    "currency": row.get("currency", "CNY"),
                    "status": row.get("status", "open"),
                }
                for row in purchase_orders
            ],
            "historical_invoice_keys": historical_keys,
            "agent_options": {"include_checklist": True},
        }

        start = time.perf_counter()
        result = evaluate_with_agent_payload(payload)
        duration_ms = max(1, int(round((time.perf_counter() - start) * 1000)))

        invoice_key = (payload["invoice"]["invoice_no"], payload["invoice"]["supplier_tax_id"])
        if invoice_key not in historical_keys:
            historical_keys.append(invoice_key)

        decision = str(result["decision"])
        decision_counter[decision] += 1
        duration_list.append(duration_ms)
        total += 1

        record = {
            "run_id": run_name,
            "sample_id": sample_id,
            "mail_dir": str(mail_dir.resolve()),
            "metadata": metadata,
            "invoice": payload["invoice"],
            "result": result,
            "duration_ms": duration_ms,
            "processed_at": datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        }

        target_dir = processed_dir if decision == "auto_post" else exception_dir
        record_path = target_dir / f"{sample_id}.json"
        record_path.write_text(json.dumps(record, ensure_ascii=True, indent=2), encoding="utf-8")

        store.log_case(
            CaseLog(
                run_id=run_name,
                sample_id=sample_id,
                invoice_no=str(payload["invoice"]["invoice_no"]),
                decision=decision,
                risk_level=str(result["risk_level"]),
                exception_type=result.get("exception_type"),
                next_action=str(result["next_action"]),
                reason=str(result["reason"]),
                agent_summary=result.get("agent_summary"),
                duration_ms=duration_ms,
                record_path=str(record_path.resolve()),
            )
        )

        if decision != "auto_post":
            store.add_exception(
                run_id=run_name,
                sample_id=sample_id,
                invoice_no=str(payload["invoice"]["invoice_no"]),
                exception_type=str(result.get("exception_type") or "manual_review"),
                risk_level=str(result["risk_level"]),
                reason=str(result["reason"]),
                supplier_email_subject=result.get("supplier_email_subject"),
                supplier_email_body=result.get("supplier_email_body"),
                review_checklist=result.get("review_checklist", []),
            )

    auto_post = decision_counter.get("auto_post", 0)
    manual_review = decision_counter.get("manual_review", 0)
    reject = decision_counter.get("reject", 0)
    avg_duration = (sum(duration_list) / len(duration_list)) if duration_list else 0.0

    summary = {
        "run_id": run_name,
        "dataset_dir": str(dataset_dir.resolve()),
        "inbox_dir": str(inbox_dir.resolve()),
        "processed_dir": str(processed_dir.resolve()),
        "exception_dir": str(exception_dir.resolve()),
        "total_cases": total,
        "auto_post_cases": auto_post,
        "manual_review_cases": manual_review,
        "reject_cases": reject,
        "automation_rate": round(auto_post / total, 4) if total else 0.0,
        "exception_rate": round((manual_review + reject) / total, 4) if total else 0.0,
        "avg_duration_ms": round(avg_duration, 2),
    }
    (processed_dir / "run_summary.json").write_text(
        json.dumps(summary, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Process an inbox batch and persist run logs.")
    parser.add_argument("--inbox-dir", required=True, help="Inbox batch directory.")
    parser.add_argument("--dataset-dir", required=True, help="Synthetic dataset directory.")
    parser.add_argument("--run-id", default="", help="Custom run id.")
    parser.add_argument("--db-path", default="data/processed/run_logs.db", help="SQLite path.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    summary_data = process_batch(
        inbox_dir=Path(args.inbox_dir),
        dataset_dir=Path(args.dataset_dir),
        run_id=args.run_id or None,
        db_path=Path(args.db_path),
    )
    print(json.dumps(summary_data, ensure_ascii=True, indent=2))
