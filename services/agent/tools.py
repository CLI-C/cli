"""Tool registry for the Agent framework.

Each tool has a name, description, JSON Schema parameters, and an execute function.
The Agent discovers and calls tools by name during its ReAct loop.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from services.core.logging import get_logger

log = get_logger("agent.tools")


@dataclass(frozen=True)
class Tool:
    """A single tool the Agent can invoke."""
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema
    execute: Callable[[dict[str, Any]], str]


@dataclass
class ToolRegistry:
    """Registry of available tools. Thread-safe for reads after registration."""

    _tools: dict[str, Tool] = field(default_factory=dict)

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            log.warning(f"Overwriting tool '{tool.name}'")
        self._tools[tool.name] = tool
        log.info(f"Registered tool: {tool.name}")

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list_tools(self) -> list[Tool]:
        return list(self._tools.values())

    def list_schemas(self) -> list[dict[str, Any]]:
        """Return tool schemas in OpenAI function-calling format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        """Execute a tool by name. Returns the result as a string."""
        tool = self._tools.get(name)
        if tool is None:
            return json.dumps({"error": f"Unknown tool: {name}"})
        try:
            log.info(f"Executing tool: {name}", extra={"tool": name})
            result = tool.execute(arguments)
            log.info(f"Tool {name} completed", extra={"tool": name})
            return result
        except Exception as e:
            log.error(f"Tool {name} failed: {e}", extra={"tool": name})
            return json.dumps({"error": str(e)})


# ── Built-in tools ───────────────────────────────────────────────────

def _query_order(args: dict[str, Any]) -> str:
    """Look up order details from the latest reconciliation report."""
    from services.core.config import LAST_REPORT_PATH
    import json as _json

    order_id = args.get("order_id", "")
    if not LAST_REPORT_PATH.exists():
        return _json.dumps({"error": "No reconciliation report available"})
    report = _json.loads(LAST_REPORT_PATH.read_text(encoding="utf-8"))
    for row in report.get("results", []):
        if row.get("order_id") == order_id:
            return _json.dumps(row, ensure_ascii=False)
    return _json.dumps({"error": f"Order {order_id} not found"})


def _check_payment(args: dict[str, Any]) -> str:
    """Check payment status for an order."""
    from services.core.config import LAST_REPORT_PATH
    import json as _json

    order_id = args.get("order_id", "")
    if not LAST_REPORT_PATH.exists():
        return _json.dumps({"error": "No reconciliation report available"})
    report = _json.loads(LAST_REPORT_PATH.read_text(encoding="utf-8"))
    for row in report.get("results", []):
        if row.get("order_id") == order_id:
            return _json.dumps({
                "order_id": order_id,
                "pay_status": row.get("pay_status"),
                "pay_amount": row.get("pay_amount"),
                "refund_amount": row.get("refund_amount"),
            }, ensure_ascii=False)
    return _json.dumps({"error": f"Order {order_id} not found"})


def _check_logistics(args: dict[str, Any]) -> str:
    """Check logistics status for an order."""
    from services.core.config import LAST_REPORT_PATH
    import json as _json

    order_id = args.get("order_id", "")
    if not LAST_REPORT_PATH.exists():
        return _json.dumps({"error": "No reconciliation report available"})
    report = _json.loads(LAST_REPORT_PATH.read_text(encoding="utf-8"))
    for row in report.get("results", []):
        if row.get("order_id") == order_id:
            return _json.dumps({
                "order_id": order_id,
                "logistics_status": row.get("logistics_status"),
            }, ensure_ascii=False)
    return _json.dumps({"error": f"Order {order_id} not found"})


def _run_reconciliation(args: dict[str, Any]) -> str:
    """Run reconciliation on uploaded CSV data."""
    import json as _json
    from services.core.config import LAST_REPORT_PATH

    if not LAST_REPORT_PATH.exists():
        return _json.dumps({"error": "No reconciliation report. Upload CSV files first."})
    report = _json.loads(LAST_REPORT_PATH.read_text(encoding="utf-8"))
    summary = {
        "total_orders": report.get("total_orders", 0),
        "decision_distribution": report.get("decision_distribution", {}),
        "exception_distribution": report.get("exception_distribution", {}),
        "automation_rate": report.get("automation_rate", 0),
    }
    return _json.dumps(summary, ensure_ascii=False)


def _create_ticket(args: dict[str, Any]) -> str:
    """Create an exception ticket (mock)."""
    import json as _json
    return _json.dumps({
        "status": "created",
        "ticket_no": f"TK-{args.get('order_id', 'unknown')}",
        "order_id": args.get("order_id"),
        "exception_type": args.get("exception_type"),
        "priority": args.get("priority", "P2"),
        "title": args.get("title", "Exception ticket"),
    }, ensure_ascii=False)


def _browse_web(args: dict[str, Any]) -> str:
    """Browse a web page using AI browser automation (placeholder)."""
    import json as _json
    url = args.get("url", "")
    task = args.get("task", "")
    return _json.dumps({
        "status": "pending",
        "url": url,
        "task": task,
        "message": "Browser Use integration ready. Configure BROWSER_USE_LLM to enable.",
    }, ensure_ascii=False)


_ALLOWED_READ_ROOTS: list[Path] | None = None


def _get_allowed_roots() -> list[Path]:
    global _ALLOWED_READ_ROOTS
    if _ALLOWED_READ_ROOTS is None:
        from services.core.config import _PROJECT_ROOT, DATA_DIR
        _ALLOWED_READ_ROOTS = [
            _PROJECT_ROOT / "data",
            _PROJECT_ROOT / "docs",
            _PROJECT_ROOT / "mock_erp",
        ]
    return _ALLOWED_READ_ROOTS


def _read_document(args: dict[str, Any]) -> str:
    """Read a document from allowed project directories only."""
    import json as _json
    from pathlib import Path

    path = args.get("path", "")
    if not path:
        return _json.dumps({"error": "No path provided"})

    full_path = Path(path).resolve()
    allowed = _get_allowed_roots()

    # Check path traversal: must be under an allowed root
    if not any(str(full_path).startswith(str(root.resolve())) for root in allowed):
        return _json.dumps({"error": f"Access denied: path must be under allowed directories (data/, docs/, mock_erp/)"})

    if not full_path.exists():
        return _json.dumps({"error": f"File not found: {path}"})
    if not full_path.is_file():
        return _json.dumps({"error": f"Not a file: {path}"})
    try:
        content = full_path.read_text(encoding="utf-8")
        if len(content) > 2000:
            content = content[:2000] + "\n... (truncated)"
        return _json.dumps({"path": str(path), "content": content}, ensure_ascii=False)
    except Exception as e:
        return _json.dumps({"error": str(e)})


# ── Default registry ─────────────────────────────────────────────────

def create_default_registry() -> ToolRegistry:
    """Create a registry pre-loaded with built-in tools."""
    registry = ToolRegistry()

    registry.register(Tool(
        name="query_order",
        description="查询订单详细信息，包括订单状态、金额、渠道等",
        parameters={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "订单ID"},
            },
            "required": ["order_id"],
        },
        execute=_query_order,
    ))

    registry.register(Tool(
        name="check_payment",
        description="查询订单的支付状态，包括支付金额、退款金额等",
        parameters={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "订单ID"},
            },
            "required": ["order_id"],
        },
        execute=_check_payment,
    ))

    registry.register(Tool(
        name="check_logistics",
        description="查询订单的物流状态",
        parameters={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "订单ID"},
            },
            "required": ["order_id"],
        },
        execute=_check_logistics,
    ))

    registry.register(Tool(
        name="run_reconciliation",
        description="执行对账，返回对账结果摘要",
        parameters={
            "type": "object",
            "properties": {},
        },
        execute=_run_reconciliation,
    ))

    registry.register(Tool(
        name="create_ticket",
        description="为异常订单创建工单",
        parameters={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "订单ID"},
                "exception_type": {"type": "string", "description": "异常类型"},
                "priority": {"type": "string", "enum": ["P1", "P2", "P3"], "description": "优先级"},
                "title": {"type": "string", "description": "工单标题"},
                "description": {"type": "string", "description": "工单描述"},
            },
            "required": ["order_id", "exception_type"],
        },
        execute=_create_ticket,
    ))

    registry.register(Tool(
        name="browse_web",
        description="使用AI浏览器自动化访问网页并执行任务",
        parameters={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "目标URL"},
                "task": {"type": "string", "description": "自然语言描述的任务"},
            },
            "required": ["url", "task"],
        },
        execute=_browse_web,
    ))

    registry.register(Tool(
        name="read_document",
        description="读取项目中的文档文件（如SOP、配置文件等）",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "文件路径"},
            },
            "required": ["path"],
        },
        execute=_read_document,
    ))

    return registry
