from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from services.rules.models import EvaluationResult, InvoiceInput


@dataclass(frozen=True)
class AgentAdvice:
    agent_summary: str
    supplier_email_subject: Optional[str]
    supplier_email_body: Optional[str]
    review_checklist: list[str]


class RuleBasedAdvisor:
    """
    Lightweight AI-agent style advisor for deterministic environments.
    This keeps outputs stable and auditable while exposing a clear contract
    that can later be replaced by an LLM-backed advisor.
    """

    def enrich_decision(self, invoice: InvoiceInput, result: EvaluationResult) -> AgentAdvice:
        exception_type = result.exception_type

        if result.decision == "auto_post":
            summary = (
                f"Invoice {invoice.invoice_no} passed all hard checks and is ready for ERP posting."
            )
            checklist = [
                "Validate posting period is open.",
                "Attach invoice document in ERP.",
                "Record posting reference in run log.",
            ]
            return AgentAdvice(
                agent_summary=summary,
                supplier_email_subject=None,
                supplier_email_body=None,
                review_checklist=checklist,
            )

        if exception_type == "amount_mismatch":
            subject = f"[Action Required] Amount mismatch for invoice {invoice.invoice_no}"
            body = (
                f"Hello,\n\n"
                f"We found an amount mismatch for invoice {invoice.invoice_no}. "
                f"Please confirm the correct amount and share supporting details "
                f"(PO, delivery confirmation, and revised invoice if needed).\n\n"
                f"Thanks."
            )
            checklist = [
                "Compare invoice total with PO total.",
                "Confirm if partial delivery happened.",
                "Escalate to procurement when mismatch remains unresolved.",
            ]
            summary = "Amount exceeds PO tolerance and requires business confirmation."
            return AgentAdvice(summary, subject, body, checklist)

        if exception_type == "missing_po":
            subject = f"[Info Needed] Missing PO for invoice {invoice.invoice_no}"
            body = (
                f"Hello,\n\n"
                f"Invoice {invoice.invoice_no} does not include a valid PO number. "
                f"Please provide the related PO so we can continue posting.\n\n"
                f"Thanks."
            )
            checklist = [
                "Request PO number from supplier or requester.",
                "Verify PO exists and status is open.",
                "Re-run validation after PO update.",
            ]
            summary = "PO reference is missing, so the invoice cannot be matched."
            return AgentAdvice(summary, subject, body, checklist)

        if exception_type == "duplicate_invoice":
            subject = f"[Confirmation Needed] Possible duplicate invoice {invoice.invoice_no}"
            body = (
                f"Hello,\n\n"
                f"Invoice {invoice.invoice_no} appears to be a duplicate submission. "
                f"Please confirm whether it should be canceled or replaced.\n\n"
                f"Thanks."
            )
            checklist = [
                "Check historical posting records and payment status.",
                "Confirm with supplier whether this is a correction invoice.",
                "Keep invoice on hold until confirmation is completed.",
            ]
            summary = "Duplicate key matched historical records; posting is blocked."
            return AgentAdvice(summary, subject, body, checklist)

        if exception_type == "bank_changed":
            subject = f"[High Risk] Bank account change for invoice {invoice.invoice_no}"
            body = (
                f"Hello,\n\n"
                f"We detected a bank account change on invoice {invoice.invoice_no}. "
                f"For security reasons, please provide an official bank change letter "
                f"and complete verification before payment processing.\n\n"
                f"Thanks."
            )
            checklist = [
                "Verify bank account change with supplier master owner.",
                "Request official stamped bank change documentation.",
                "Require finance manager approval before posting.",
            ]
            summary = "Bank account differs from master data and needs high-risk approval."
            return AgentAdvice(summary, subject, body, checklist)

        if exception_type == "supplier_mismatch":
            subject = f"[Verification Needed] Supplier mismatch for invoice {invoice.invoice_no}"
            body = (
                f"Hello,\n\n"
                f"Supplier details on invoice {invoice.invoice_no} do not match our records. "
                f"Please verify supplier legal name and tax ID.\n\n"
                f"Thanks."
            )
            checklist = [
                "Validate supplier legal name and tax ID.",
                "Check whether supplier onboarding is pending.",
                "Route to vendor master team if master data update is required.",
            ]
            summary = "Supplier identity mismatch was detected against master data."
            return AgentAdvice(summary, subject, body, checklist)

        if exception_type == "low_confidence":
            summary = (
                "OCR confidence is below threshold. Manual validation is needed before posting."
            )
            checklist = [
                "Open invoice image and verify extracted fields.",
                "Correct invoice number, amount, and PO values.",
                "Resubmit for rule evaluation.",
            ]
            return AgentAdvice(summary, None, None, checklist)

        if exception_type == "attachment_missing":
            subject = f"[Info Needed] Missing attachment for invoice {invoice.invoice_no}"
            body = (
                f"Hello,\n\n"
                f"We received metadata for invoice {invoice.invoice_no}, but the attachment is missing. "
                f"Please resend the invoice file (PDF or image).\n\n"
                f"Thanks."
            )
            checklist = [
                "Confirm whether attachment exists in source email.",
                "Request a re-send if file is missing or corrupted.",
                "Resume processing after attachment is available.",
            ]
            summary = "Attachment is missing, so invoice details cannot be validated."
            return AgentAdvice(summary, subject, body, checklist)

        summary = "Invoice requires manual review due to policy checks."
        checklist = [
            "Validate core fields against source document.",
            "Confirm supplier and PO mapping.",
            "Document resolution reason in run log.",
        ]
        return AgentAdvice(summary, None, None, checklist)

