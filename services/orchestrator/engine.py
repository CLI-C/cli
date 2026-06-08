"""Workflow engine: state-machine-driven process orchestration.

Defines a workflow as a directed graph of nodes:
  action       — execute a function
  condition    — branch based on a predicate
  human_gate   — pause for human approval
  parallel     — run multiple branches concurrently

The recon workflow:
  upload → reconcile → agent_enrich → human_approval → rpa_submit → verify
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from services.core.logging import get_logger

log = get_logger("orchestrator")


class NodeType(str, Enum):
    ACTION = "action"
    CONDITION = "condition"
    HUMAN_GATE = "human_gate"
    PARALLEL = "parallel"


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    WAITING = "waiting"  # human_gate waiting for approval
    SKIPPED = "skipped"


@dataclass
class NodeResult:
    """Result of executing a workflow node."""
    node_id: str
    status: NodeStatus
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0


@dataclass
class WorkflowNode:
    """A single node in the workflow."""
    id: str
    type: NodeType
    name: str
    # For action nodes
    handler: Callable[[dict[str, Any]], Any] | None = None
    # For condition nodes
    predicate: Callable[[dict[str, Any]], bool] | None = None
    true_next: str | None = None
    false_next: str | None = None
    # For human_gate nodes
    approval_required: bool = True
    # Common
    next_node: str | None = None
    on_error: str | None = None  # fallback node id


@dataclass
class WorkflowRun:
    """Runtime state of a workflow execution."""
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    status: str = "running"  # running, completed, failed, waiting
    current_node: str | None = None
    context: dict[str, Any] = field(default_factory=dict)
    results: dict[str, NodeResult] = field(default_factory=dict)
    history: list[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    @property
    def duration_ms(self) -> float:
        end = self.finished_at or time.time()
        return (end - self.started_at) * 1000


@dataclass
class WorkflowEngine:
    """Executes workflows defined as node graphs."""
    _nodes: dict[str, WorkflowNode] = field(default_factory=dict)
    _runs: dict[str, WorkflowRun] = field(default_factory=dict)

    def add_node(self, node: WorkflowNode) -> None:
        self._nodes[node.id] = node

    def get_node(self, node_id: str) -> WorkflowNode | None:
        return self._nodes.get(node_id)

    def start(self, start_node_id: str, context: dict[str, Any] | None = None) -> WorkflowRun:
        """Start a new workflow run."""
        run = WorkflowRun(context=context or {})
        self._runs[run.run_id] = run
        run.current_node = start_node_id
        log.info(f"Workflow {run.run_id} started at node '{start_node_id}'")
        self._run_until_blocked(run)
        return run

    def approve(self, run_id: str) -> WorkflowRun | None:
        """Approve a human_gate node and continue the workflow."""
        run = self._runs.get(run_id)
        if not run or run.status != "waiting":
            return None
        node = self._nodes.get(run.current_node)
        if node and node.type == NodeType.HUMAN_GATE:
            run.results[run.current_node] = NodeResult(
                node_id=run.current_node,
                status=NodeStatus.COMPLETED,
                output="approved",
            )
            run.status = "running"
            next_id = node.next_node
            if next_id:
                run.current_node = next_id
                self._run_until_blocked(run)
        return run

    def get_run(self, run_id: str) -> WorkflowRun | None:
        return self._runs.get(run_id)

    def _run_until_blocked(self, run: WorkflowRun) -> None:
        """Execute nodes until we hit a human_gate, error, or end."""
        while run.current_node and run.status == "running":
            node = self._nodes.get(run.current_node)
            if not node:
                log.error(f"Node '{run.current_node}' not found")
                run.status = "failed"
                break

            run.history.append(run.current_node)
            result = self._execute_node(node, run)
            run.results[node.id] = result

            if result.status == NodeStatus.COMPLETED:
                next_id = self._next_node(node, run)
                if next_id:
                    run.current_node = next_id
                else:
                    run.current_node = None
                    run.status = "completed"
                    run.finished_at = time.time()
                    log.info(f"Workflow {run.run_id} completed in {run.duration_ms:.0f}ms")
                    break
            elif result.status == NodeStatus.WAITING:
                run.status = "waiting"
                log.info(f"Workflow {run.run_id} waiting for approval at '{node.id}'")
                break
            elif result.status == NodeStatus.FAILED:
                if node.on_error:
                    run.current_node = node.on_error
                else:
                    run.status = "failed"
                    run.finished_at = time.time()
                    log.error(f"Workflow {run.run_id} failed at '{node.id}': {result.error}")
                    break

    def _execute_node(self, node: WorkflowNode, run: WorkflowRun) -> NodeResult:
        """Execute a single node."""
        start = time.time()
        log.info(f"Executing node '{node.id}' ({node.type.value})")

        try:
            if node.type == NodeType.ACTION:
                if node.handler:
                    output = node.handler(run.context)
                    run.context[f"{node.id}_output"] = output
                    return NodeResult(
                        node_id=node.id, status=NodeStatus.COMPLETED,
                        output=output, duration_ms=(time.time() - start) * 1000,
                    )
                return NodeResult(node_id=node.id, status=NodeStatus.COMPLETED)

            elif node.type == NodeType.CONDITION:
                if node.predicate:
                    result = node.predicate(run.context)
                    run.context[f"{node.id}_result"] = result
                    return NodeResult(
                        node_id=node.id, status=NodeStatus.COMPLETED,
                        output=result, duration_ms=(time.time() - start) * 1000,
                    )
                return NodeResult(node_id=node.id, status=NodeStatus.COMPLETED, output=True)

            elif node.type == NodeType.HUMAN_GATE:
                return NodeResult(
                    node_id=node.id, status=NodeStatus.WAITING,
                    output="Awaiting human approval",
                    duration_ms=(time.time() - start) * 1000,
                )

            elif node.type == NodeType.PARALLEL:
                # Execute all branches sequentially (true parallel needs asyncio)
                branch_ids = run.context.get(f"{node.id}_branches", [])
                branch_results = {}
                for branch_id in branch_ids:
                    branch_node = self._nodes.get(branch_id)
                    if branch_node:
                        branch_result = self._execute_node(branch_node, run)
                        branch_results[branch_id] = branch_result
                run.context[f"{node.id}_results"] = branch_results
                return NodeResult(
                    node_id=node.id, status=NodeStatus.COMPLETED,
                    output=branch_results,
                    duration_ms=(time.time() - start) * 1000,
                )

            return NodeResult(node_id=node.id, status=NodeStatus.COMPLETED)

        except Exception as e:
            return NodeResult(
                node_id=node.id, status=NodeStatus.FAILED,
                error=str(e), duration_ms=(time.time() - start) * 1000,
            )

    def _next_node(self, node: WorkflowNode, run: WorkflowRun) -> str | None:
        """Determine the next node based on node type and output."""
        if node.type == NodeType.CONDITION:
            result = run.context.get(f"{node.id}_result", False)
            return node.true_next if result else node.false_next
        return node.next_node


# ── Pre-built recon workflow ─────────────────────────────────────────

def create_recon_workflow() -> WorkflowEngine:
    """Create the standard reconciliation workflow."""
    engine = WorkflowEngine()

    engine.add_node(WorkflowNode(
        id="upload", type=NodeType.ACTION, name="上传CSV文件",
        next_node="reconcile",
    ))
    engine.add_node(WorkflowNode(
        id="reconcile", type=NodeType.ACTION, name="执行对账",
        next_node="agent_enrich",
    ))
    engine.add_node(WorkflowNode(
        id="agent_enrich", type=NodeType.ACTION, name="Agent增强分析",
        next_node="check_exceptions",
    ))
    engine.add_node(WorkflowNode(
        id="check_exceptions", type=NodeType.CONDITION, name="检查是否有异常",
        predicate=lambda ctx: ctx.get("exception_count", 0) > 0,
        true_next="human_approval",
        false_next="done",
    ))
    engine.add_node(WorkflowNode(
        id="human_approval", type=NodeType.HUMAN_GATE, name="人工审批",
        next_node="rpa_submit",
    ))
    engine.add_node(WorkflowNode(
        id="rpa_submit", type=NodeType.ACTION, name="RPA提交工单",
        next_node="verify",
    ))
    engine.add_node(WorkflowNode(
        id="verify", type=NodeType.ACTION, name="验证结果",
        next_node=None,
    ))
    engine.add_node(WorkflowNode(
        id="done", type=NodeType.ACTION, name="完成（无异常）",
        next_node=None,
    ))

    return engine
