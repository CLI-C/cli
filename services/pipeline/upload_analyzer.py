from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from services.agent import RuleBasedAdvisor
from services.rules import InvoiceInput, PurchaseOrder, RuleEngine, SupplierMaster


INVOICE_PATTERNS: dict[str, re.Pattern[str]] = {
    "invoice_no": re.compile(r"^InvoiceNo:\s*(.+)$", re.IGNORECASE),
    "supplier_name": re.compile(r"^Supplier:\s*(.+)$", re.IGNORECASE),
    "supplier_tax_id": re.compile(r"^SupplierTaxID:\s*(.+)$", re.IGNORECASE),
    "po_no": re.compile(r"^PO:\s*(.+)$", re.IGNORECASE),
    "total_amount": re.compile(r"^AmountTotal:\s*(.+)$", re.IGNORECASE),
    "tax_amount": re.compile(r"^TaxAmount:\s*(.+)$", re.IGNORECASE),
    "invoice_date": re.compile(r"^InvoiceDate:\s*(.+)$", re.IGNORECASE),
    "bank_account": re.compile(r"^BankAccount:\s*(.+)$", re.IGNORECASE),
    "ocr_confidence": re.compile(r"^OCRConfidence\(simulated\):\s*(.+)$", re.IGNORECASE),
}


def _load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_master_data(dataset_dir: Path) -> tuple[dict[str, SupplierMaster], dict[str, SupplierMaster], dict[str, PurchaseOrder]]:
    suppliers = [
        SupplierMaster(
            supplier_id=row["supplier_id"],
            supplier_name=row["supplier_name"],
            supplier_tax_id=row["supplier_tax_id"],
            bank_account=row["bank_account"],
        )
        for row in _load_csv(dataset_dir / "suppliers.csv")
    ]
    pos = [
        PurchaseOrder(
            po_no=row["po_no"],
            supplier_id=row["supplier_id"],
            total_amount=float(row["total_amount"]),
            currency=row.get("currency", "CNY"),
            status=row.get("status", "open"),
        )
        for row in _load_csv(dataset_dir / "purchase_orders.csv")
    ]
    suppliers_by_id = {s.supplier_id: s for s in suppliers}
    suppliers_by_tax = {s.supplier_tax_id: s for s in suppliers}
    po_index = {p.po_no: p for p in pos}
    return suppliers_by_id, suppliers_by_tax, po_index


def parse_invoice_text(text: str, filename: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    for line in text.splitlines():
        line = line.strip()
        for key, pattern in INVOICE_PATTERNS.items():
            match = pattern.match(line)
            if match:
                data[key] = match.group(1).strip()

    def _flt(key: str, default: float) -> float:
        try:
            return float(str(data.get(key, default)))
        except ValueError:
            return default

    po_no = str(data.get("po_no", "")).strip()
    if po_no.upper() == "N/A":
        po_no = ""

    return {
        "invoice_no": str(data.get("invoice_no", Path(filename).stem)),
        "supplier_id": None,
        "supplier_name": str(data.get("supplier_name", "UNKNOWN SUPPLIER")),
        "supplier_tax_id": str(data.get("supplier_tax_id", "")),
        "po_no": po_no,
        "total_amount": _flt("total_amount", 0.0),
        "tax_amount": _flt("tax_amount", 0.0),
        "invoice_date": str(data.get("invoice_date", "2026-01-01")),
        "bank_account": str(data.get("bank_account", "")),
        "ocr_confidence": _flt("ocr_confidence", 0.9),
        "has_attachment": True,
        "currency": "CNY",
    }


def parse_invoice_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(content.splitlines())
    rows: list[dict[str, Any]] = []
    for row in reader:
        rows.append(
            {
                "invoice_no": row.get("invoice_no", ""),
                "supplier_id": row.get("supplier_id") or None,
                "supplier_name": row.get("supplier_name", ""),
                "supplier_tax_id": row.get("supplier_tax_id", ""),
                "po_no": row.get("po_no") or None,
                "total_amount": float(row.get("total_amount", "0") or 0),
                "tax_amount": float(row.get("tax_amount", "0") or 0),
                "invoice_date": row.get("invoice_date", "2026-01-01"),
                "bank_account": row.get("bank_account", ""),
                "ocr_confidence": float(row.get("ocr_confidence", "0.9") or 0.9),
                "has_attachment": str(row.get("has_attachment", "true")).lower() in {"true", "1", "yes"},
                "currency": row.get("currency", "CNY"),
            }
        )
    return rows


def analyze_invoice_payloads(
    payloads: list[dict[str, Any]],
    dataset_dir: Path,
) -> dict[str, Any]:
    suppliers_by_id, suppliers_by_tax, po_index = load_master_data(dataset_dir)
    engine = RuleEngine()
    advisor = RuleBasedAdvisor()
    historical: set[tuple[str, str]] = set()

    results: list[dict[str, Any]] = []
    decision_count: dict[str, int] = {"auto_post": 0, "manual_review": 0, "reject": 0}
    exception_count: dict[str, int] = {}

    for item in payloads:
        invoice = InvoiceInput(**item)
        result = engine.evaluate(
            invoice=invoice,
            suppliers_by_id=suppliers_by_id,
            suppliers_by_tax_id=suppliers_by_tax,
            po_index=po_index,
            historical_keys=historical,
        )
        advice = advisor.enrich_decision(invoice=invoice, result=result)
        historical.add((invoice.invoice_no, invoice.supplier_tax_id))

        decision_count[result.decision] = decision_count.get(result.decision, 0) + 1
        key = result.exception_type or "none"
        exception_count[key] = exception_count.get(key, 0) + 1

        results.append(
            {
                "invoice": asdict(invoice),
                "decision": result.decision,
                "risk_level": result.risk_level,
                "exception_type": result.exception_type,
                "reason": result.reason,
                "next_action": result.next_action,
                "agent_summary": advice.agent_summary,
                "review_checklist": advice.review_checklist,
            }
        )

    total = len(results)
    return {
        "total_invoices": total,
        "decision_distribution": decision_count,
        "exception_distribution": exception_count,
        "automation_rate": round((decision_count.get("auto_post", 0) / total), 4) if total else 0.0,
        "results": results,
    }


def parse_uploaded_file(name: str, content: bytes) -> list[dict[str, Any]]:
    suffix = Path(name).suffix.lower()
    text = content.decode("utf-8", errors="ignore")
    if suffix == ".csv":
        return parse_invoice_csv(text)
    if suffix not in {".txt", ".csv"}:
        raise ValueError(f"Unsupported file type: {suffix}")
    return [parse_invoice_text(text, filename=name)]


def save_analysis_json(report: dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path
