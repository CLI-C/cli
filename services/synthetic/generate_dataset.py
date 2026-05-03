from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

from services.rules.engine import RuleEngine
from services.rules.models import InvoiceInput, PurchaseOrder, SupplierMaster


DEFAULT_SCENARIO_WEIGHTS = {
    "normal": 0.60,
    "amount_mismatch": 0.10,
    "missing_po": 0.08,
    "supplier_mismatch": 0.06,
    "duplicate_invoice": 0.05,
    "bank_changed": 0.04,
    "low_confidence": 0.04,
    "attachment_missing": 0.03,
}


def build_scenario_plan(total_count: int, rng: random.Random) -> list[str]:
    scenario_counts: dict[str, int] = {}
    assigned = 0
    for scenario, weight in DEFAULT_SCENARIO_WEIGHTS.items():
        count = int(total_count * weight)
        scenario_counts[scenario] = count
        assigned += count

    if assigned < total_count:
        scenario_counts["normal"] += total_count - assigned

    scenarios: list[str] = []
    for scenario, count in scenario_counts.items():
        scenarios.extend([scenario] * count)
    rng.shuffle(scenarios)
    return scenarios


def generate_suppliers(count: int, rng: random.Random) -> list[SupplierMaster]:
    suppliers: list[SupplierMaster] = []
    for idx in range(1, count + 1):
        supplier_id = f"SUP{idx:04d}"
        tax_digits = "".join(str(rng.randint(0, 9)) for _ in range(15))
        bank_account = "62" + "".join(str(rng.randint(0, 9)) for _ in range(16))
        suppliers.append(
            SupplierMaster(
                supplier_id=supplier_id,
                supplier_name=f"SAMPLE Supplier {idx:03d}",
                supplier_tax_id=tax_digits,
                bank_account=bank_account,
            )
        )
    return suppliers


def generate_purchase_orders(
    suppliers: list[SupplierMaster],
    count: int,
    rng: random.Random,
) -> list[PurchaseOrder]:
    purchase_orders: list[PurchaseOrder] = []
    po_id = 1

    # Ensure every supplier has at least one PO, so dataset generation is stable.
    for supplier in suppliers:
        total_amount = round(rng.uniform(800.0, 30000.0), 2)
        purchase_orders.append(
            PurchaseOrder(
                po_no=f"PO2026{po_id:06d}",
                supplier_id=supplier.supplier_id,
                total_amount=total_amount,
                currency="CNY",
                status="open",
            )
        )
        po_id += 1

    # Fill remaining POs with random suppliers.
    while len(purchase_orders) < count:
        supplier = rng.choice(suppliers)
        total_amount = round(rng.uniform(800.0, 30000.0), 2)
        purchase_orders.append(
            PurchaseOrder(
                po_no=f"PO2026{po_id:06d}",
                supplier_id=supplier.supplier_id,
                total_amount=total_amount,
                currency="CNY",
                status="open",
            )
        )
        po_id += 1

    return purchase_orders


def mutate_tax_id(tax_id: str) -> str:
    if not tax_id:
        return tax_id
    last_digit = "9" if tax_id[-1] != "9" else "8"
    return tax_id[:-1] + last_digit


def mutate_bank_account(account: str) -> str:
    if len(account) < 4:
        return account + "99"
    return account[:-2] + "99"


def make_invoice_base(
    sample_index: int,
    supplier: SupplierMaster,
    po: PurchaseOrder,
    rng: random.Random,
) -> InvoiceInput:
    day_offset = rng.randint(0, 90)
    invoice_date = (datetime(2026, 1, 1) + timedelta(days=day_offset)).strftime("%Y-%m-%d")
    near_po_amount = po.total_amount * (1 + rng.uniform(-0.01, 0.01))
    total_amount = round(max(100.0, near_po_amount), 2)
    tax_amount = round(total_amount * 0.13, 2)
    return InvoiceInput(
        invoice_no=f"INV2026{sample_index:07d}",
        supplier_id=supplier.supplier_id,
        supplier_name=supplier.supplier_name,
        supplier_tax_id=supplier.supplier_tax_id,
        po_no=po.po_no,
        total_amount=total_amount,
        tax_amount=tax_amount,
        invoice_date=invoice_date,
        bank_account=supplier.bank_account,
        ocr_confidence=round(rng.uniform(0.90, 0.99), 2),
        has_attachment=True,
        currency="CNY",
    )


def apply_scenario(
    invoice: InvoiceInput,
    scenario: str,
    rng: random.Random,
    duplicate_candidates: list[tuple[str, str]],
    tax_to_supplier: dict[str, SupplierMaster],
    po_total: float,
) -> InvoiceInput:
    invoice_dict = asdict(invoice)

    if scenario == "amount_mismatch":
        invoice_dict["total_amount"] = round(po_total * (1 + rng.uniform(0.08, 0.35)), 2)
        invoice_dict["tax_amount"] = round(invoice_dict["total_amount"] * 0.13, 2)
    elif scenario == "missing_po":
        invoice_dict["po_no"] = ""
    elif scenario == "supplier_mismatch":
        invoice_dict["supplier_tax_id"] = mutate_tax_id(invoice.supplier_tax_id)
    elif scenario == "duplicate_invoice" and duplicate_candidates:
        dup_invoice_no, dup_tax_id = rng.choice(duplicate_candidates)
        supplier = tax_to_supplier[dup_tax_id]
        invoice_dict["invoice_no"] = dup_invoice_no
        invoice_dict["supplier_id"] = supplier.supplier_id
        invoice_dict["supplier_name"] = supplier.supplier_name
        invoice_dict["supplier_tax_id"] = dup_tax_id
        invoice_dict["bank_account"] = supplier.bank_account
    elif scenario == "bank_changed":
        invoice_dict["bank_account"] = mutate_bank_account(invoice.bank_account)
    elif scenario == "low_confidence":
        invoice_dict["ocr_confidence"] = round(rng.uniform(0.55, 0.79), 2)
    elif scenario == "attachment_missing":
        invoice_dict["has_attachment"] = False

    return InvoiceInput(**invoice_dict)


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    field_names = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=field_names)
        writer.writeheader()
        writer.writerows(rows)


def write_invoice_document(path: Path, invoice: InvoiceInput, scenario: str) -> None:
    content = [
        "SAMPLE INVOICE - TEST ONLY",
        "NOT A REAL TAX DOCUMENT",
        "",
        f"InvoiceNo: {invoice.invoice_no}",
        f"Supplier: {invoice.supplier_name}",
        f"SupplierTaxID: {invoice.supplier_tax_id}",
        f"PO: {invoice.po_no or 'N/A'}",
        f"AmountTotal: {invoice.total_amount:.2f}",
        f"TaxAmount: {invoice.tax_amount:.2f}",
        f"InvoiceDate: {invoice.invoice_date}",
        f"BankAccount: {invoice.bank_account}",
        f"OCRConfidence(simulated): {invoice.ocr_confidence:.2f}",
        f"ScenarioTag: {scenario}",
    ]
    path.write_text("\n".join(content), encoding="utf-8")


def run(output_root: Path, count: int, seed: int, suppliers_count: int, po_count: int) -> Path:
    rng = random.Random(seed)
    engine = RuleEngine()

    suppliers = generate_suppliers(suppliers_count, rng)
    purchase_orders = generate_purchase_orders(suppliers, po_count, rng)
    tax_to_supplier = {s.supplier_tax_id: s for s in suppliers}
    supplier_by_id = {s.supplier_id: s for s in suppliers}
    supplier_by_tax = {s.supplier_tax_id: s for s in suppliers}
    po_index = {po.po_no: po for po in purchase_orders}
    po_by_supplier: dict[str, list[PurchaseOrder]] = {}
    for po in purchase_orders:
        po_by_supplier.setdefault(po.supplier_id, []).append(po)

    scenarios = build_scenario_plan(count, rng)
    run_id = datetime.now().strftime("batch_%Y%m%d_%H%M%S")
    run_dir = output_root / run_id
    docs_dir = run_dir / "invoice_docs"
    run_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    historical_keys: set[tuple[str, str]] = set()
    duplicate_candidates: list[tuple[str, str]] = []
    invoice_rows: list[dict[str, object]] = []
    truth_rows: list[dict[str, object]] = []
    email_rows: list[dict[str, object]] = []

    for idx, scenario in enumerate(scenarios, start=1):
        supplier = rng.choice(suppliers)
        po = rng.choice(po_by_supplier[supplier.supplier_id])
        base_invoice = make_invoice_base(idx, supplier, po, rng)
        invoice = apply_scenario(
            base_invoice,
            scenario,
            rng,
            duplicate_candidates,
            tax_to_supplier,
            po.total_amount,
        )

        result = engine.evaluate(
            invoice=invoice,
            suppliers_by_id=supplier_by_id,
            suppliers_by_tax_id=supplier_by_tax,
            po_index=po_index,
            historical_keys=historical_keys,
        )

        invoice_key = (invoice.invoice_no, invoice.supplier_tax_id)
        if invoice_key not in historical_keys:
            historical_keys.add(invoice_key)
            duplicate_candidates.append(invoice_key)

        sample_id = f"SAMPLE-{idx:05d}"
        document_name = f"{sample_id}_{invoice.invoice_no}.txt"
        write_invoice_document(docs_dir / document_name, invoice, scenario)

        invoice_rows.append(
            {
                "sample_id": sample_id,
                "scenario": scenario,
                "invoice_no": invoice.invoice_no,
                "supplier_id": invoice.supplier_id,
                "supplier_name": invoice.supplier_name,
                "supplier_tax_id": invoice.supplier_tax_id,
                "po_no": invoice.po_no,
                "total_amount": invoice.total_amount,
                "tax_amount": invoice.tax_amount,
                "invoice_date": invoice.invoice_date,
                "bank_account": invoice.bank_account,
                "ocr_confidence": invoice.ocr_confidence,
                "has_attachment": invoice.has_attachment,
                "currency": invoice.currency,
                "document_path": str((docs_dir / document_name).resolve()),
            }
        )

        truth_rows.append(
            {
                "sample_id": sample_id,
                "scenario": scenario,
                "expected_decision": result.decision,
                "expected_risk_level": result.risk_level,
                "expected_exception_type": result.exception_type,
                "expected_next_action": result.next_action,
                "expected_reason": result.reason,
                "rule_hits": result.rule_hits,
            }
        )

        email_rows.append(
            {
                "sample_id": sample_id,
                "mail_subject": f"Invoice {invoice.invoice_no} from {invoice.supplier_name}",
                "sender": f"ap-{invoice.supplier_id.lower()}@sample-vendor.test",
                "received_at": f"{invoice.invoice_date} 09:30:00",
                "attachment_name": document_name,
            }
        )

    supplier_rows = [asdict(supplier) for supplier in suppliers]
    po_rows = [asdict(po) for po in purchase_orders]

    write_csv(run_dir / "suppliers.csv", supplier_rows)
    write_csv(run_dir / "purchase_orders.csv", po_rows)
    write_csv(run_dir / "invoices.csv", invoice_rows)
    write_csv(run_dir / "emails.csv", email_rows)
    write_csv(run_dir / "ground_truth.csv", truth_rows)

    summary = {
        "run_id": run_id,
        "seed": seed,
        "sample_count": count,
        "supplier_count": suppliers_count,
        "po_count": po_count,
        "scenario_distribution": dict(Counter(row["scenario"] for row in invoice_rows)),
        "expected_decision_distribution": dict(
            Counter(row["expected_decision"] for row in truth_rows)
        ),
        "output_dir": str(run_dir.resolve()),
    }
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )

    return run_dir


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate synthetic AP invoice dataset.")
    parser.add_argument("--output-dir", default="data/synthetic", help="Root output directory.")
    parser.add_argument("--count", type=int, default=120, help="Number of invoice samples.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility.")
    parser.add_argument("--suppliers", type=int, default=25, help="Number of suppliers.")
    parser.add_argument("--purchase-orders", type=int, default=80, help="Number of purchase orders.")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    out_dir = run(
        output_root=Path(args.output_dir),
        count=args.count,
        seed=args.seed,
        suppliers_count=args.suppliers,
        po_count=args.purchase_orders,
    )
    print(f"Synthetic dataset generated: {out_dir.resolve()}")
