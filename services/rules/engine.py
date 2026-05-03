from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .models import EvaluationResult, InvoiceInput, PurchaseOrder, SupplierMaster


@dataclass(frozen=True)
class RuleConfig:
    ocr_confidence_threshold: float = 0.82
    amount_tolerance_ratio: float = 0.02


class RuleEngine:
    """
    Deterministic rule engine used as a safety baseline.
    AI agent outputs can enrich explanations, but this engine owns hard checks.
    """

    def __init__(self, config: Optional[RuleConfig] = None) -> None:
        self.config = config or RuleConfig()

    def evaluate(
        self,
        invoice: InvoiceInput,
        suppliers_by_id: dict[str, SupplierMaster],
        suppliers_by_tax_id: dict[str, SupplierMaster],
        po_index: dict[str, PurchaseOrder],
        historical_keys: set[tuple[str, str]],
    ) -> EvaluationResult:
        rule_hits: list[str] = []

        if not invoice.has_attachment:
            rule_hits.append("attachment_missing")
            return EvaluationResult(
                decision="manual_review",
                risk_level="medium",
                exception_type="attachment_missing",
                reason="Invoice attachment is missing.",
                next_action="route_for_approval",
                draft_message="Please provide the missing attachment for this invoice.",
                rule_hits=rule_hits,
            )

        if invoice.ocr_confidence < self.config.ocr_confidence_threshold:
            rule_hits.append("low_confidence")
            return EvaluationResult(
                decision="manual_review",
                risk_level="medium",
                exception_type="low_confidence",
                reason=(
                    f"OCR confidence {invoice.ocr_confidence:.2f} is below threshold "
                    f"{self.config.ocr_confidence_threshold:.2f}."
                ),
                next_action="route_for_approval",
                draft_message="Please review extracted fields due to low OCR confidence.",
                rule_hits=rule_hits,
            )

        invoice_key = (invoice.invoice_no, invoice.supplier_tax_id)
        if invoice_key in historical_keys:
            rule_hits.append("duplicate_invoice")
            return EvaluationResult(
                decision="reject",
                risk_level="high",
                exception_type="duplicate_invoice",
                reason="Duplicate invoice detected by invoice number and supplier tax ID.",
                next_action="send_supplier_email",
                draft_message="This invoice appears to be a duplicate. Please confirm.",
                rule_hits=rule_hits,
            )

        if not invoice.po_no:
            rule_hits.append("missing_po")
            return EvaluationResult(
                decision="manual_review",
                risk_level="medium",
                exception_type="missing_po",
                reason="PO number is missing from the invoice.",
                next_action="send_supplier_email",
                draft_message="Please provide the related purchase order number.",
                rule_hits=rule_hits,
            )

        supplier = self._resolve_supplier(invoice, suppliers_by_id, suppliers_by_tax_id)
        if supplier is None:
            rule_hits.append("supplier_mismatch")
            return EvaluationResult(
                decision="reject",
                risk_level="high",
                exception_type="supplier_mismatch",
                reason="Supplier is not in the master data.",
                next_action="route_for_approval",
                draft_message="Supplier details do not match the master record.",
                rule_hits=rule_hits,
            )

        if supplier.supplier_tax_id != invoice.supplier_tax_id:
            rule_hits.append("supplier_mismatch")
            return EvaluationResult(
                decision="manual_review",
                risk_level="high",
                exception_type="supplier_mismatch",
                reason="Supplier tax ID does not match master data.",
                next_action="route_for_approval",
                draft_message="Tax ID mismatch detected. Please verify supplier details.",
                rule_hits=rule_hits,
            )

        if supplier.bank_account != invoice.bank_account:
            rule_hits.append("bank_changed")
            return EvaluationResult(
                decision="manual_review",
                risk_level="high",
                exception_type="bank_changed",
                reason="Supplier bank account differs from master data.",
                next_action="route_for_approval",
                draft_message="Bank account changed. Approval is required before posting.",
                rule_hits=rule_hits,
            )

        po = po_index.get(invoice.po_no)
        if po is None:
            rule_hits.append("missing_po")
            return EvaluationResult(
                decision="manual_review",
                risk_level="medium",
                exception_type="missing_po",
                reason="PO number is not found in the system.",
                next_action="route_for_approval",
                draft_message="PO was not found. Please validate purchasing records.",
                rule_hits=rule_hits,
            )

        if po.supplier_id != supplier.supplier_id:
            rule_hits.append("supplier_mismatch")
            return EvaluationResult(
                decision="manual_review",
                risk_level="high",
                exception_type="supplier_mismatch",
                reason="PO supplier does not match invoice supplier.",
                next_action="route_for_approval",
                draft_message="Supplier mismatch between invoice and PO.",
                rule_hits=rule_hits,
            )

        tolerance = po.total_amount * self.config.amount_tolerance_ratio
        if abs(invoice.total_amount - po.total_amount) > tolerance:
            rule_hits.append("amount_mismatch")
            return EvaluationResult(
                decision="manual_review",
                risk_level="medium",
                exception_type="amount_mismatch",
                reason=(
                    f"Invoice amount {invoice.total_amount:.2f} differs from PO amount "
                    f"{po.total_amount:.2f} beyond tolerance {tolerance:.2f}."
                ),
                next_action="route_for_approval",
                draft_message="Amount mismatch detected. Please review before posting.",
                rule_hits=rule_hits,
            )

        rule_hits.append("auto_post_ready")
        return EvaluationResult(
            decision="auto_post",
            risk_level="low",
            exception_type=None,
            reason="All mandatory checks passed.",
            next_action="post_to_erp",
            draft_message=None,
            rule_hits=rule_hits,
        )

    @staticmethod
    def _resolve_supplier(
        invoice: InvoiceInput,
        suppliers_by_id: dict[str, SupplierMaster],
        suppliers_by_tax_id: dict[str, SupplierMaster],
    ) -> Optional[SupplierMaster]:
        if invoice.supplier_id and invoice.supplier_id in suppliers_by_id:
            return suppliers_by_id[invoice.supplier_id]
        return suppliers_by_tax_id.get(invoice.supplier_tax_id)

