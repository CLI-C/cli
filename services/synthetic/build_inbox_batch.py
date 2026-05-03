from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def to_bool(value: str) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def build(dataset_dir: Path, output_root: Path) -> Path:
    invoices = {row["sample_id"]: row for row in read_csv(dataset_dir / "invoices.csv")}
    emails = read_csv(dataset_dir / "emails.csv")
    truths = {row["sample_id"]: row for row in read_csv(dataset_dir / "ground_truth.csv")}

    output_dir = output_root / f"{dataset_dir.name}_inbox"
    output_dir.mkdir(parents=True, exist_ok=True)

    index_rows: list[dict[str, str]] = []
    for seq, email in enumerate(emails, start=1):
        sample_id = email["sample_id"]
        invoice = invoices[sample_id]
        truth = truths.get(sample_id, {})
        mail_dir = output_dir / f"mail_{seq:05d}_{sample_id}"
        attachments_dir = mail_dir / "attachments"
        mail_dir.mkdir(parents=True, exist_ok=True)
        attachments_dir.mkdir(parents=True, exist_ok=True)

        has_attachment = to_bool(invoice["has_attachment"])
        source_doc_path = Path(invoice["document_path"])
        copied_files: list[str] = []
        if has_attachment and source_doc_path.exists():
            target_name = source_doc_path.name
            shutil.copy2(source_doc_path, attachments_dir / target_name)
            copied_files.append(target_name)

        if invoice.get("po_no"):
            po_note_name = f"{sample_id}_po_reference.txt"
            po_note_content = (
                "SAMPLE PO REFERENCE - TEST ONLY\n"
                f"SampleID: {sample_id}\n"
                f"PONo: {invoice['po_no']}\n"
            )
            (attachments_dir / po_note_name).write_text(po_note_content, encoding="utf-8")
            copied_files.append(po_note_name)

        body = (
            f"SAMPLE EMAIL - TEST ONLY\n\n"
            f"Please process invoice {invoice['invoice_no']}.\n"
            f"Supplier: {invoice['supplier_name']}\n"
            f"PO: {invoice.get('po_no') or 'N/A'}\n"
            f"Scenario: {invoice['scenario']}\n"
        )
        (mail_dir / "body.txt").write_text(body, encoding="utf-8")

        metadata = {
            "sample_id": sample_id,
            "mail_subject": email["mail_subject"],
            "sender": email["sender"],
            "received_at": email["received_at"],
            "invoice_no": invoice["invoice_no"],
            "supplier_name": invoice["supplier_name"],
            "scenario": invoice["scenario"],
            "has_attachment": has_attachment,
            "attachments": copied_files,
            "expected_decision": truth.get("expected_decision"),
            "expected_exception_type": truth.get("expected_exception_type"),
            "expected_next_action": truth.get("expected_next_action"),
        }
        (mail_dir / "metadata.json").write_text(
            json.dumps(metadata, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )

        index_rows.append(
            {
                "mail_dir": str(mail_dir.resolve()),
                "sample_id": sample_id,
                "invoice_no": invoice["invoice_no"],
                "scenario": invoice["scenario"],
                "has_attachment": str(has_attachment),
                "attachment_count": str(len(copied_files)),
                "expected_decision": truth.get("expected_decision", ""),
            }
        )

    index_path = output_dir / "mail_index.csv"
    with index_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(index_rows[0].keys()))
        writer.writeheader()
        writer.writerows(index_rows)

    summary = {
        "dataset_dir": str(dataset_dir.resolve()),
        "output_dir": str(output_dir.resolve()),
        "mail_count": len(index_rows),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    return output_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build inbox batch folders for Yingdao RPA.")
    parser.add_argument("--dataset-dir", required=True, help="Synthetic dataset batch directory.")
    parser.add_argument("--output-root", default="data/inbox", help="Inbox root directory.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    out = build(Path(args.dataset_dir), Path(args.output_root))
    print(f"Inbox batch generated: {out.resolve()}")

