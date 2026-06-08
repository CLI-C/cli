"""Workflow routes: start, approve, visualization."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from services.core.logging import get_logger

log = get_logger("api.workflow")
router = APIRouter()

# Module-level engine instance (persists across requests)
_engine = None
_engine_runs: dict = {}


def _get_engine():
    global _engine
    if _engine is None:
        from services.orchestrator.engine import WorkflowEngine
        _engine = WorkflowEngine()
        # Register the recon workflow nodes
        from services.orchestrator.engine import create_recon_workflow
        _engine = create_recon_workflow()
    return _engine


@router.post("/api/workflow/start")
async def api_workflow_start():
    """Start the recon workflow."""
    engine = _get_engine()
    run = engine.start("upload", {})
    _engine_runs[run.run_id] = run
    return JSONResponse({
        "run_id": run.run_id,
        "status": run.status,
        "current_node": run.current_node,
    })


@router.post("/api/workflow/{run_id}/approve")
async def api_workflow_approve(run_id: str):
    """Approve a human_gate node in the workflow."""
    engine = _get_engine()
    run = engine.approve(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Workflow run not found or not waiting")
    return JSONResponse({
        "run_id": run.run_id,
        "status": run.status,
        "current_node": run.current_node,
    })


@router.get("/api/workflow/visual")
async def api_workflow_visual():
    """Return workflow graph data for visualization."""
    engine = _get_engine()

    nodes = []
    edges = []
    for node_id in ["upload", "reconcile", "agent_enrich", "check_exceptions", "human_approval", "rpa_submit", "verify", "done"]:
        node = engine.get_node(node_id)
        if node:
            nodes.append({
                "id": node.id,
                "name": node.name,
                "type": node.type.value,
            })
            if node.next_node:
                edges.append({"from": node.id, "to": node.next_node, "label": ""})
            if node.true_next:
                edges.append({"from": node.id, "to": node.true_next, "label": "是"})
            if node.false_next:
                edges.append({"from": node.id, "to": node.false_next, "label": "否"})

    return JSONResponse({"nodes": nodes, "edges": edges})
