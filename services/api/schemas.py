from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class SupplierMasterPayload(BaseModel):
    supplier_id: str
    supplier_name: str
    supplier_tax_id: str
    bank_account: str


class PurchaseOrderPayload(BaseModel):
    po_no: str
    supplier_id: str
    total_amount: float
    currency: str = "CNY"
    status: str = "open"


class InvoicePayload(BaseModel):
    invoice_no: str
    supplier_id: Optional[str] = None
    supplier_name: str
    supplier_tax_id: str
    po_no: Optional[str] = None
    total_amount: float
    tax_amount: float
    invoice_date: str
    bank_account: str
    ocr_confidence: float = Field(ge=0.0, le=1.0)
    has_attachment: bool = True
    currency: str = "CNY"


class EvaluationRequest(BaseModel):
    invoice: InvoicePayload
    suppliers: list[SupplierMasterPayload]
    purchase_orders: list[PurchaseOrderPayload]
    historical_invoice_keys: list[tuple[str, str]] = Field(default_factory=list)


class EvaluationResponse(BaseModel):
    decision: str
    risk_level: str
    exception_type: Optional[str]
    reason: str
    next_action: str
    draft_message: Optional[str]
    rule_hits: list[str]


class AgentOptions(BaseModel):
    language: str = "en-US"
    tone: str = "professional"
    include_checklist: bool = True


class AgentEvaluationRequest(EvaluationRequest):
    agent_options: AgentOptions = Field(default_factory=AgentOptions)


class AgentEvaluationResponse(EvaluationResponse):
    agent_summary: str
    supplier_email_subject: Optional[str]
    supplier_email_body: Optional[str]
    review_checklist: list[str] = Field(default_factory=list)
