from __future__ import annotations

from fastapi import FastAPI

from services.agent import RuleBasedAdvisor
from services.api.schemas import (
    AgentEvaluationRequest,
    AgentEvaluationResponse,
    EvaluationRequest,
    EvaluationResponse,
)
from services.rules import InvoiceInput, PurchaseOrder, RuleEngine, SupplierMaster
from services.runtime import RunStore

app = FastAPI(
    title="RPA Agent Rule Engine API",
    version="0.1.0",
    description="Deterministic AP invoice evaluation API for Yingdao RPA integration.",
)

engine = RuleEngine()
advisor = RuleBasedAdvisor()
store = RunStore()


@app.get("/")
def root() -> dict[str, object]:
    return {
        "service": "RPA Agent API",
        "status": "running",
        "endpoints": [
            "GET /health",
            "GET /metrics",
            "GET /exceptions?status=open&limit=100",
            "POST /evaluate",
            "POST /evaluate_with_agent",
        ],
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics")
def metrics() -> dict[str, float | int]:
    return store.get_global_metrics()


@app.get("/exceptions")
def exceptions(status: str = "open", limit: int = 100) -> dict[str, object]:
    return {"status": status, "items": store.list_exceptions(status=status, limit=limit)}


@app.post("/evaluate", response_model=EvaluationResponse)
def evaluate(payload: EvaluationRequest) -> EvaluationResponse:
    result = _evaluate_core(payload)
    return EvaluationResponse(**result.__dict__)


@app.post("/evaluate_with_agent", response_model=AgentEvaluationResponse)
def evaluate_with_agent(payload: AgentEvaluationRequest) -> AgentEvaluationResponse:
    result = _evaluate_core(payload)
    invoice = InvoiceInput(**payload.invoice.model_dump())
    advice = advisor.enrich_decision(invoice=invoice, result=result)
    return AgentEvaluationResponse(
        **result.__dict__,
        agent_summary=advice.agent_summary,
        supplier_email_subject=advice.supplier_email_subject,
        supplier_email_body=advice.supplier_email_body,
        review_checklist=advice.review_checklist if payload.agent_options.include_checklist else [],
    )


def _evaluate_core(payload: EvaluationRequest):
    invoice = InvoiceInput(**payload.invoice.model_dump())

    suppliers = [SupplierMaster(**row.model_dump()) for row in payload.suppliers]
    suppliers_by_id = {row.supplier_id: row for row in suppliers}
    suppliers_by_tax_id = {row.supplier_tax_id: row for row in suppliers}

    purchase_orders = [PurchaseOrder(**row.model_dump()) for row in payload.purchase_orders]
    po_index = {row.po_no: row for row in purchase_orders}

    return engine.evaluate(
        invoice=invoice,
        suppliers_by_id=suppliers_by_id,
        suppliers_by_tax_id=suppliers_by_tax_id,
        po_index=po_index,
        historical_keys=set(payload.historical_invoice_keys),
    )
