from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class SupplierMaster:
    supplier_id: str
    supplier_name: str
    supplier_tax_id: str
    bank_account: str


@dataclass(frozen=True)
class PurchaseOrder:
    po_no: str
    supplier_id: str
    total_amount: float
    currency: str = "CNY"
    status: str = "open"


@dataclass(frozen=True)
class InvoiceInput:
    invoice_no: str
    supplier_id: Optional[str]
    supplier_name: str
    supplier_tax_id: str
    po_no: Optional[str]
    total_amount: float
    tax_amount: float
    invoice_date: str
    bank_account: str
    ocr_confidence: float
    has_attachment: bool
    currency: str = "CNY"


@dataclass(frozen=True)
class EvaluationResult:
    decision: str
    risk_level: str
    exception_type: Optional[str]
    reason: str
    next_action: str
    draft_message: Optional[str] = None
    rule_hits: list[str] = field(default_factory=list)

