"""Tests for services.agent.tools — tool registry and security."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class ToolRegistryTests(unittest.TestCase):
    """Test the ToolRegistry class."""

    def test_register_and_get(self):
        from services.agent.tools import Tool, ToolRegistry
        registry = ToolRegistry()
        tool = Tool(
            name="test_tool",
            description="A test tool",
            parameters={"type": "object", "properties": {}},
            execute=lambda args: "ok",
        )
        registry.register(tool)
        self.assertIs(registry.get("test_tool"), tool)
        self.assertIsNone(registry.get("nonexistent"))

    def test_list_tools(self):
        from services.agent.tools import Tool, ToolRegistry
        registry = ToolRegistry()
        registry.register(Tool(name="a", description="a", parameters={}, execute=lambda x: "a"))
        registry.register(Tool(name="b", description="b", parameters={}, execute=lambda x: "b"))
        tools = registry.list_tools()
        self.assertEqual(len(tools), 2)
        names = {t.name for t in tools}
        self.assertEqual(names, {"a", "b"})

    def test_list_schemas_format(self):
        from services.agent.tools import Tool, ToolRegistry
        registry = ToolRegistry()
        registry.register(Tool(
            name="my_tool",
            description="desc",
            parameters={"type": "object", "properties": {"x": {"type": "string"}}},
            execute=lambda x: "ok",
        ))
        schemas = registry.list_schemas()
        self.assertEqual(len(schemas), 1)
        self.assertEqual(schemas[0]["type"], "function")
        self.assertEqual(schemas[0]["function"]["name"], "my_tool")

    def test_list_schemas_returns_copy(self):
        """list_schemas() should return a new list each time, not a shared reference."""
        from services.agent.tools import Tool, ToolRegistry
        registry = ToolRegistry()
        registry.register(Tool(name="x", description="x", parameters={}, execute=lambda x: "x"))
        s1 = registry.list_schemas()
        s1.append({"type": "function", "function": {"name": "injected"}})
        s2 = registry.list_schemas()
        self.assertEqual(len(s2), 1)  # Should not be polluted

    def test_execute_unknown_tool(self):
        from services.agent.tools import ToolRegistry
        registry = ToolRegistry()
        result = json.loads(registry.execute("nonexistent", {}))
        self.assertIn("error", result)

    def test_execute_tool_success(self):
        from services.agent.tools import Tool, ToolRegistry
        registry = ToolRegistry()
        registry.register(Tool(
            name="echo",
            description="echo",
            parameters={},
            execute=lambda args: json.dumps({"echo": args.get("msg", "")}),
        ))
        result = json.loads(registry.execute("echo", {"msg": "hello"}))
        self.assertEqual(result["echo"], "hello")

    def test_execute_tool_error(self):
        from services.agent.tools import Tool, ToolRegistry
        registry = ToolRegistry()
        registry.register(Tool(
            name="fail",
            description="fails",
            parameters={},
            execute=lambda args: 1 / 0,
        ))
        result = json.loads(registry.execute("fail", {}))
        self.assertIn("error", result)

    def test_create_default_registry(self):
        from services.agent.tools import create_default_registry
        registry = create_default_registry()
        tools = registry.list_tools()
        names = {t.name for t in tools}
        expected = {"query_order", "check_payment", "check_logistics", "run_reconciliation", "create_ticket", "browse_web", "read_document"}
        self.assertEqual(names, expected)


class ReadDocumentSecurityTests(unittest.TestCase):
    """Test that _read_document prevents path traversal."""

    def test_rejects_absolute_path_outside_roots(self):
        from services.agent.tools import create_default_registry
        registry = create_default_registry()
        result = json.loads(registry.execute("read_document", {"path": "/etc/passwd"}))
        self.assertIn("error", result)
        self.assertIn("Access denied", result["error"])

    def test_rejects_relative_traversal(self):
        from services.agent.tools import create_default_registry
        registry = create_default_registry()
        result = json.loads(registry.execute("read_document", {"path": "../../.env"}))
        self.assertIn("error", result)
        self.assertIn("Access denied", result["error"])

    def test_rejects_windows_system_path(self):
        from services.agent.tools import create_default_registry
        registry = create_default_registry()
        result = json.loads(registry.execute("read_document", {"path": "C:\\Windows\\System32\\config\\SAM"}))
        self.assertIn("error", result)

    def test_allows_read_from_data_dir(self):
        from services.agent.tools import create_default_registry
        registry = create_default_registry()
        # Read a file that should exist in data/
        result = json.loads(registry.execute("read_document", {"path": "data/recon_samples/orders.csv"}))
        # Should succeed (content) or fail with "not found", but NOT "Access denied"
        if "error" in result:
            self.assertNotIn("Access denied", result["error"])
        else:
            self.assertIn("content", result)

    def test_empty_path_returns_error(self):
        from services.agent.tools import create_default_registry
        registry = create_default_registry()
        result = json.loads(registry.execute("read_document", {"path": ""}))
        self.assertIn("error", result)


if __name__ == "__main__":
    unittest.main()
